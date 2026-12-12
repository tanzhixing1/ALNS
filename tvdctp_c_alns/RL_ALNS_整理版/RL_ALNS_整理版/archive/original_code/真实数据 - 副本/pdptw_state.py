# pdptw_state.py  —— 改进版
# -*- coding: utf-8 -*-

INF_PENALTY = 100000.0

class PDPTWState:
    def __init__(self, data):
        self.data = data
        self.routes = []  # list of dicts
        self.cached_cost = None

        self.next_tractor_id = 0
        self.next_truck_id = 0
        self.next_drone_id = 0

        # penalties
        self.penalty_timewindow = 1000.0          # 每单位迟到时间的罚则
        self.penalty_capacity = 1000.0
        self.penalty_missing = INF_PENALTY
        self.penalty_max_distance = 1000.0
        self.penalty_drone_mismatch = 10000.0     # 无人机与载体、续航等不一致
        self.penalty_wait_tractor = 10.0
        self.penalty_wait_truck = 10.0

        # 供无人机-卡车同步计算用（由 compute_route_metrics 填充）
        self._truck_time_index = {}  # key=(truck_id, node) -> (arr, dep, idx)

     # ===== 工具：判断是否客户节点 =====
    def _is_customer_node(self, node: int) -> bool:
        """判断该 node 是否为顾客节点（有送/取货订单）。"""
        if node is None:
            return False
        if self.data.find_order_by_delivery_node(node):
            return True
        if self.data.find_order_by_pickup_node(node):
            return True
        return False

    # ===== 工具：删除一条无人机路线 =====
    def _remove_drone_route(self, drone_route):
        """
        从 self.routes 中删除一条无人机路径，同时从载体卡车的 carried_drones 中移除其 id。
        不做其他副作用。
        """
        dr_id = drone_route.get("id")
        carrier = drone_route.get("carrier")

        # 先从 routes 列表里删掉这条无人机路径
        if drone_route in self.routes:
            self.routes.remove(drone_route)

        # 再从载体卡车的 carried_drones 里清理它的 id
        if carrier is not None:
            for r in self.routes:
                if r.get("type") == "truck" and r.get("id") == carrier:
                    cds = r.get("carried_drones", [])
                    if dr_id in cds:
                        cds.remove(dr_id)
                    break

    # ---------- 车辆构建 ----------
    def new_vehicle(self, vtype, **kwargs):
        if vtype == "tractor":
            vid = self.next_tractor_id; self.next_tractor_id += 1
            r = {
                "type": "tractor",
                "id": vid,
                "path": [self.data.depot_id, self.data.trailer_depot_id],
                "waiting_time": 0.0,
            }
            self.routes.append(r)
            return r
        elif vtype == "truck":
            vid = self.next_truck_id; self.next_truck_id += 1
            r = {
                "type": "truck",
                "id": vid,
                "path": [self.data.hub_id, self.data.hub_id] if self.data.hub_id is not None else [],
                "capacity": kwargs.get("capacity", self.data.truck_capacity),
                "max_drones": kwargs.get("max_drones", self.data.max_drones_per_truck),
                "carried_drones": [],
                "waiting_time": 0.0,
                "drone_ops": [],
            }
            self.routes.append(r)
            return r
        elif vtype == "drone":
            vid = self.next_drone_id; self.next_drone_id += 1
            dtype = kwargs.get("drone_type", "default")
            carrier = kwargs.get("carrier")
            r = {
                "type": "drone",
                "id": vid,
                "path": [],
                "drone_type": dtype,
                "carrier": carrier,             # 载体卡车 id（int）
                "launch_node": kwargs.get("launch_node"),
                "recover_node": kwargs.get("recover_node"),
                # 由 compute_route_metrics 填充
                "launch_time": None,
                "recover_time": None,
            }
            self.routes.append(r)
            if carrier is not None:
                for tr in self.routes:
                    if tr.get("type") == "truck" and tr.get("id") == carrier:
                        tr.setdefault("carried_drones", []).append(vid)
            return r
        else:
            raise ValueError(f"未知车辆类型: {vtype}")

    # ---------- 工具 ----------
    def _service_time_at(self, node: int) -> float:
        data = self.data
        # container 装/拆卸
        for c in data.containers.values():
            if node == c.get("origin") or node == c.get("assigned_hub"):
                return float(c.get("service_time", 0.0))
        # 订单
        did = data.find_order_by_delivery_node(node)
        if did:
            return float(data.orders["delivery"][did].get("service_time", 0.0))
        pid = data.find_order_by_pickup_node(node)
        if pid:
            return float(data.orders["pickup"][pid].get("service_time", 0.0))
        return 0.0

    def _time_window_of(self, node: int):
        """返回该节点的时间窗 [earliest, latest] 或 None。"""
        data = self.data
        did = data.find_order_by_delivery_node(node)
        if did:
            return data.orders["delivery"][did].get("time_window")
        pid = data.find_order_by_pickup_node(node)
        if pid:
            return data.orders["pickup"][pid].get("time_window")
        return None

    def _shift_truck_timeline_after(self, truck_route, start_idx, delta):
        """
        将卡车在路径索引 start_idx（含）之后的所有到/离时刻整体顺延 delta。
        同时更新 travel_time、_truck_time_index。
        """
        if delta <= 0:
            return
        arr = truck_route["arrival_times"]
        dep = truck_route["departure_times"]
        for k in range(start_idx, len(arr)):
            arr[k] += delta
            dep[k] += delta
            # 更新全局索引
            node_k = truck_route["path"][k]
            self._truck_time_index[(truck_route["id"], node_k)] = (arr[k], dep[k], k)
        # 行程总时长也需要加上等待
        truck_route["travel_time"] = dep[-1]
        # 记录等待
        truck_route["waiting_time"] = truck_route.get("waiting_time", 0.0) + delta

    def _get_unvisited_customers(self):
        """
        返回当前解中未被访问的客户节点列表（仅客户节点，忽略 hub/仓库）
        """
        data = self.data

        # 1) 客户节点集合：优先用实例里的 customers_id；否则从订单推断
        if hasattr(data, "customers_id") and data.customers_id:
            customer_nodes = set(map(int, data.customers_id))
        else:
            customer_nodes = {int(o["destination"]) for o in data.orders["delivery"].values()}
            customer_nodes |= {int(o["origin"]) for o in data.orders["pickup"].values()}

        # 2) 只统计路径里“属于客户集合”的已访问节点
        visited_customers = set()
        for r in self.routes:
            for node in r.get("path", []):
                if node in customer_nodes:
                    visited_customers.add(int(node))

        # 3) 差集：未访问客户节点
        return sorted(list(customer_nodes - visited_customers))

    # ---------- 路径度量 ----------
    def compute_route_metrics(self):
        """计算所有路线的：距离、到离时刻、等待/迟到时间、动态载重/峰值、（无人机）能耗与时序。"""
        data = self.data
        self._truck_time_index.clear()

        # 初始化字段
        for r in self.routes:
            r.update({
                "distance": 0.0,
                "arrival_times": [],
                "departure_times": [],
                "travel_time": 0.0,
                "load": 0.0,                # 对于卡车：峰值载重
                "waiting_time": 0.0,        # 早到等待时间总和
                "late_time": 0.0,           # 迟到总和（用于罚则）
                "late_nodes": [],           # [(node, late_amount), ...]
                "energy": 0.0,              # 无人机能耗
                "payload": 0.0,             # 无人机“平均/总计”载重（留作参考）
                "peak_payload": 0.0,        # 无人机峰值载重（容量校验）
                "load_trace": [],
            })

        # === 先算拖拉机/卡车（提供无人机同步基准） ===
        for r in self.routes:
            vtype = r["type"]
            if vtype not in ("tractor", "truck"):
                continue
            path = r.get("path", [])
            if not path:
                continue

            tt = data.get_tt(vtype)
            cur_t = 0.0
            arrival, departure = [], []
            total_dist, waiting, late_sum = 0.0, 0.0, 0.0

            # 预处理：本车路线服务的订单集合（用于初始载重）
            deliveries_in_route, pickups_in_route = set(), set()
            for node in path:
                did = data.find_order_by_delivery_node(node)
                pid = data.find_order_by_pickup_node(node)
                if did: deliveries_in_route.add(did)
                if pid: pickups_in_route.add(pid)

            initial_delivery_load = sum(data.orders["delivery"][did]["weight"] for did in deliveries_in_route)
            cur_load = initial_delivery_load
            peak_load = cur_load
            load_trace = [("START", cur_load)]

            for i, node in enumerate(path):
                if i > 0:
                    prev = path[i-1]
                    cur_t += tt[prev][node]
                    total_dist += data.dist_matrix[prev][node]

                # 早到等待 / 迟到记录
                tw = self._time_window_of(node)
                a = cur_t
                if tw:
                    if a < tw[0]:
                        waiting += (tw[0] - a)
                        a = tw[0]
                    # 服务发生在 a；若 a 晚于 tw[1]，记迟到
                    if a > tw[1]:
                        late = a - tw[1]
                        late_sum += late
                        r["late_nodes"].append((node, late))

                s = self._service_time_at(node)
                cur_t = a + s
                arrival.append(a)
                departure.append(cur_t)

                # 动态载重更新：先送后取
                did = data.find_order_by_delivery_node(node)
                if did:
                    w = data.orders["delivery"][did]["weight"]
                    cur_load = max(cur_load - w, 0.0)
                    peak_load = max(peak_load, cur_load)
                    load_trace.append((f"DEL-{did}@{node}", cur_load))
                pid = data.find_order_by_pickup_node(node)
                if pid:
                    w = data.orders["pickup"][pid]["weight"]
                    cur_load += w
                    peak_load = max(peak_load, cur_load)
                    load_trace.append((f"PU-{pid}@{node}", cur_load))

                # 记录索引（仅卡车，用于无人机同步）
                if vtype == "truck":
                    self._truck_time_index[(r["id"], node)] = (a, cur_t, i)

            r.update({
                "distance": total_dist,
                "arrival_times": arrival,
                "departure_times": departure,
                "waiting_time": waiting,
                "late_time": late_sum,
                "travel_time": cur_t,
                "initial_delivery_load": initial_delivery_load,
                "load": peak_load,
                "load_trace": load_trace,
            })

        # === 再算无人机（新版：支持多客户、多 pickup、多 delivery、动态载荷、R4 能耗公式） ===
        for r in self.routes:
            if r["type"] != "drone":
                continue

            path = r.get("path", [])
            if len(path) < 2:
                continue

            dtype = r.get("drone_type", "default")
            d_speed = max(self.data.drone_speed.get(dtype, 1.0), 1e-6)
            battery = self.data.drone_battery.get(dtype, float("inf"))
            capacity = self.data.drone_payload_capacity.get(dtype, float("inf"))

            # ---------- 初始化 ----------
            launch_node = r.get("launch_node")
            recover_node = r.get("recover_node")
            carrier = r.get("carrier")

            # 卡车的 launch departure 时间作为无人机起飞时间
            launch_time = None
            if carrier is not None and launch_node is not None:
                info = self._truck_time_index.get((carrier, launch_node))
                if info:
                    launch_time = float(info[1])

            # 默认从 0 开始计时（若没有载体）
            cur_t = 0.0 if launch_time is None else launch_time

            arrival, departure = [], []

            # ---------- 动态载荷 ----------
            cur_payload = 0.0

            # 初始载荷：无人机路径中所有 delivery 订单的重量总和
            # pickup 在途中动态增加
            for node in path[1:-1]:
                did = self.data.find_order_by_delivery_node(node)
                if did:
                    cur_payload += self.data.orders["delivery"][did]["weight"]

            peak_payload = cur_payload

            # ---------- 飞行主循环 ----------
            total_dist = 0.0
            energy = 0.0

            for i in range(len(path)):
                node = path[i]

                # 飞行段（prev → node）
                if i > 0:
                    prev = path[i - 1]
                    seg_dist = self.data.dist_matrix[prev][node]
                    seg_time = seg_dist / d_speed
                    total_dist += seg_dist
                    cur_t += seg_time

                    # R4 能耗：(Dorling et al., 2017)提出的载重线性回归模型
                    energy += (0.217 * cur_payload + 0.185) * (seg_dist/self.data.drone_battery.get(dtype, 0.0))

                # 到达 node
                a = cur_t
                s = self._service_time_at(node)
                cur_t = a + s
                arrival.append(a)
                departure.append(cur_t)

                # 动态载荷：先送后取
                did = self.data.find_order_by_delivery_node(node)
                if did:
                    w = self.data.orders["delivery"][did]["weight"]
                    cur_payload = max(cur_payload - w, 0.0)

                pid = self.data.find_order_by_pickup_node(node)
                if pid:
                    w = self.data.orders["pickup"][pid]["weight"]
                    cur_payload += w

                peak_payload = max(peak_payload, cur_payload)

                # 容量检查
                if cur_payload > capacity + 1e-9:
                    r["_capacity_exceed"] = True
                else:
                    r["_capacity_exceed"] = False

            # ---------- 回收点时序同步 ----------
            recover_time = None
            if carrier is not None and recover_node is not None:
                info2 = self._truck_time_index.get((carrier, recover_node))
                if info2:
                    recover_time = info2[0]

            r.update({
                "distance": total_dist,
                "arrival_times": arrival,
                "departure_times": departure,
                "travel_time": (departure[-1] - (launch_time if launch_time else arrival[0])),
                "energy": energy,
                "payload": None,  # 已不使用
                "peak_payload": peak_payload,
                "launch_time": launch_time,
                "recover_time": recover_time,
            })

    # ---------- 可行性检查 ----------
    def check_feasibility_full(self):
        data = self.data
        # 兜底：确保已有度量
        need_compute = False
        for r in self.routes:
            if "arrival_times" not in r:
                need_compute = True
                break
        if need_compute:
            self.compute_route_metrics()

        feasible, penalty = True, 0.0
        detail = {
            "missing_orders": [],
            "duplicate_orders": [],
            "timewindow_violations": [],   # (route_type, route_id, node, late_amount)
            "capacity_violations": [],     # (truck_id, peak, cap)
            "distance_violations": [],     # (route_id, dist, maxd)
            "drone_violations": [],        # tuples with reason
            "floor_violations": [],
        }

        # —— A. 服务完整性：每个订单（送/取）必须且仅一次 ——
        all_orders = list(data.orders["delivery"].keys()) + list(data.orders["pickup"].keys())
        served_by = {oid: [] for oid in all_orders}

        unvisited = self._get_unvisited_customers()
        detail["unvisited_customers"] = unvisited
        if unvisited:
            feasible = False
            penalty += self.penalty_missing * len(unvisited)

        # —— B. 时间窗迟到罚则 ——
        for r in self.routes:
            # 已在 compute 中把迟到聚合到 r["late_time"] & late_nodes
            late_sum = float(r.get("late_time", 0.0))
            if late_sum > 0:
                feasible = False
                penalty += self.penalty_timewindow * late_sum
                for node, late in r.get("late_nodes", []):
                    detail["timewindow_violations"].append((r["type"], r["id"], node, late))

        # —— C. 车辆容量（卡车） ——
        for r in self.routes:
            if r["type"] == "truck" and r.get("load", 0.0) > self.data.truck_capacity:
                feasible = False
                over = r["load"] - self.data.truck_capacity
                detail["capacity_violations"].append((r["id"], r["load"], self.data.truck_capacity))
                penalty += self.penalty_capacity * over

        # —— D. 距离上限 ——
        for r in self.routes:
            maxd = self.data.max_distance.get(r["type"]) or None
            if maxd and r.get("distance", 0.0) > maxd:
                feasible = False
                detail["distance_violations"].append((r["id"], r["distance"], maxd))
                penalty += self.penalty_max_distance * (r["distance"] - maxd)

        # —— E. 无人机续航/载荷/同步/路径一致性 ——
        for r in self.routes:
            if r["type"] != "drone":
                continue
            dtype = r.get("drone_type", "default")

            # 1) 续航与峰值载荷
            if r.get("energy", 0.0) > self.data.drone_battery.get(dtype, 0.0):
                feasible = False
                detail["drone_violations"].append((r["id"], "energy_exceed"))
                penalty += self.penalty_drone_mismatch
            if r.get("peak_payload", 0.0) > self.data.drone_payload_capacity.get(dtype, 0.0):
                feasible = False
                detail["drone_violations"].append((r["id"], "payload_exceed"))
                penalty += self.penalty_drone_mismatch

            # 2) 路径一致性：末节点应等于 recover（若指定）。launch 允许灵活，不强制在载体路径上。
            path = r.get("path", [])
            recover_node = r.get("recover_node")
            if recover_node is not None and (len(path) == 0 or path[-1] != recover_node):
                feasible = False
                detail["drone_violations"].append((r["id"], "recover_node_mismatch"))
                penalty += self.penalty_drone_mismatch

            # 3) 与载体卡车的时序一致性（允许双方等待对齐）
            carrier = r.get("carrier")
            if carrier is None:
                feasible = False
                detail["drone_violations"].append((r["id"], "missing_carrier"))
                penalty += self.penalty_drone_mismatch
                continue
            if recover_node is None:
                feasible = False
                detail["drone_violations"].append((r["id"], "missing_recover_node"))
                penalty += self.penalty_drone_mismatch
                continue

            # 回收点必须在载体卡车路径中
            carrier_recover = self._truck_time_index.get((carrier, recover_node))
            if carrier_recover is None:
                feasible = False
                detail["drone_violations"].append((r["id"], "carrier_path_missing_recover"))
                penalty += self.penalty_drone_mismatch
                continue

            # 起飞时间：若 compute 阶段未对齐到卡车离开时刻，则用无人机自身第一站到达兜底
            launch_time = r.get("launch_time")
            if launch_time is None:
                if r.get("arrival_times"):
                    launch_time = float(r["arrival_times"][0])
                    r["launch_time"] = launch_time
                else:
                    feasible = False
                    detail["drone_violations"].append((r["id"], "missing_launch_time"))
                    penalty += self.penalty_drone_mismatch
                    continue

            # 无人机飞行完成时刻
            drone_finish_time = r["departure_times"][-1] if r.get("departure_times") else None
            if (drone_finish_time is None) or (drone_finish_time < launch_time):
                feasible = False
                detail["drone_violations"].append((r["id"], "invalid_flight_time"))
                penalty += self.penalty_drone_mismatch
                continue

            # 载体在恢复点的到/离 & 索引
            rec_arr, rec_dep, rec_idx = carrier_recover

            if rec_arr <= drone_finish_time <= rec_dep:
                # 自然对齐，无需等待
                pass
            elif drone_finish_time < rec_arr:
                # 无人机早到 —— 无人机在回收点等待至卡车到达
                wait_delta = rec_arr - drone_finish_time
                # 延长无人机最后一个节点的离开时刻与飞行总时长
                r["departure_times"][-1] += wait_delta
                r["travel_time"] += wait_delta
                r["loiter_time"] = r.get("loiter_time", 0.0) + wait_delta
                # （能耗若要计入悬停能耗，可在此添加：energy += hover_power * wait_delta）
            else:
                # 无人机晚到 —— 卡车在回收点等待至无人机返回
                wait_delta = drone_finish_time - rec_dep
                # 找到卡车路线对象
                truck_route = None
                for _tr in self.routes:
                    if _tr["type"] == "truck" and _tr["id"] == carrier:
                        truck_route = _tr
                        break
                if truck_route is None:
                    feasible = False
                    detail["drone_violations"].append((r["id"], "carrier_missing"))
                    penalty += self.penalty_drone_mismatch
                    continue

                # 顺延卡车在回收点及其后的所有到/离时刻，并累计等待
                self._shift_truck_timeline_after(truck_route, rec_idx, wait_delta)
                # 注意：_shift_truck_timeline_after 已同步更新 _truck_time_index，后续无人机也能继续对齐

        # —— F. 楼层规则：floor=1 只能无人机服务 ——
        for oid, lst in served_by.items():
            info = data.orders["delivery"].get(oid) or data.orders["pickup"].get(oid)
            if info and int(info.get("floor", 0)) == 1:
                for mode, rid in lst:
                    if mode == "truck":
                        feasible = False
                        detail["floor_violations"].append((oid, rid))
                        penalty += self.penalty_drone_mismatch

        return feasible, penalty, detail

    def cascade_remove_from_truck(self, truck_id: int, node_idx: int) -> dict:
        """
        从指定卡车 truck_id 的路径上删除位置为 node_idx 的节点，并触发级联删除：
        - 删除依赖该节点的所有无人机子路线；
        - 对每条被删除无人机的“回收卡车”，从其回收点开始截断尾部路径；
        - 若截断尾部路径中包含客户节点，同样加入删除集合；
        该过程可能引发二次级联（因为截断后会导致更多无人机失去锚点），
        因此使用 while 循环直到结构稳定为止。

        返回:
            {
                "removed_customers": [node_id, ...],
                "removed_drones": [drone_id, ...],
                "touched_trucks": [truck_id, ...]
            }
        """
        # ===== 0. 找到对应卡车 =====
        truck_route = None
        for r in self.routes:
            if r.get("type") == "truck" and r.get("id") == truck_id:
                truck_route = r
                break
        if truck_route is None:
            raise ValueError(f"cascade_remove_from_truck: 未找到 id={truck_id} 的卡车路径。")

        path = truck_route.get("path", [])
        if not (0 <= node_idx < len(path)):
            raise IndexError(f"cascade_remove_from_truck: node_idx={node_idx} 越界。")

        node = path[node_idx]

        removed_customers = set()
        removed_drones = set()
        touched_trucks = set()
        touched_trucks.add(truck_id)

        # 若被删的是客户，记录之
        if self._is_customer_node(node):
            removed_customers.add(node)

        # ===== 1. 从卡车路径中删除该节点 =====
        del path[node_idx]

        # 特殊情况：如果路径太短，至少保证 hub->hub 的结构
        if len(path) < 2:
            hub = self.data.hub_id or self.data.depot_id
            truck_route["path"] = [hub, hub]

        # ===== 2. 进入级联循环：不断删除失去锚点的无人机，并截断相应卡车尾部 =====
        changed = True
        while changed:
            changed = False

            # --- 2.1 预先构造：卡车路径节点集合，用于快速判断 launch/recover 是否仍在路径上 ---
            truck_paths = {}
            for r in self.routes:
                if r.get("type") == "truck":
                    tid = r.get("id")
                    truck_paths[tid] = set(r.get("path", []))

            # --- 2.2 找出所有“失去锚点或包含已删除客户”的无人机 ---
            drones_to_remove = []

            for r in self.routes:
                if r.get("type") != "drone":
                    continue

                carrier = r.get("carrier")
                launch_node = r.get("launch_node")
                recover_node = r.get("recover_node")
                dpath = r.get("path", [])

                invalidate = False

                # 条件1：载体不存在或载体路径不存在
                carrier_path_nodes = truck_paths.get(carrier)
                if carrier is None or carrier_path_nodes is None:
                    invalidate = True
                else:
                    # 条件2：launch 或 recover 不在载体路径中
                    if (launch_node is not None) and (launch_node not in carrier_path_nodes):
                        invalidate = True
                    if (recover_node is not None) and (recover_node not in carrier_path_nodes):
                        invalidate = True

                # 条件3：无人机路径中的客户已经被删除（被前面级联删除过）
                if not invalidate and removed_customers:
                    for dn in dpath[1:-1]:
                        if self._is_customer_node(dn) and dn in removed_customers:
                            invalidate = True
                            break

                if invalidate:
                    drones_to_remove.append(r)

            if not drones_to_remove:
                break  # 当前轮次没有新的无人机被删除，级联结束

            # --- 2.3 处理待删除的无人机 ---
            for dr in drones_to_remove:
                if dr not in self.routes:
                    continue  # 已经在之前轮次被删了

                dr_id = dr.get("id")
                carrier = dr.get("carrier")
                recover_node = dr.get("recover_node")
                dpath = dr.get("path", [])

                # 记录：无人机路径中由其服务的客户，都要变成“未服务”节点
                for dn in dpath[1:-1]:  # 排除首尾锚点
                    if self._is_customer_node(dn):
                        removed_customers.add(dn)

                # 从状态中删除这条无人机路径
                self._remove_drone_route(dr)
                removed_drones.add(dr_id)
                changed = True  # 触发下一轮级联

                # --- 2.4 对载体卡车从 recover_node 之后截断尾部路径 ---
                if carrier is not None and recover_node is not None:
                    carrier_truck = None
                    for r2 in self.routes:
                        if r2.get("type") == "truck" and r2.get("id") == carrier:
                            carrier_truck = r2
                            break

                    if carrier_truck is None:
                        # 载体本身已被删除，跳过
                        continue

                    tpath = carrier_truck.get("path", [])
                    if recover_node not in tpath:
                        # 回收节点本身不在路径上了，无法截断，跳过
                        continue

                    rec_idx = tpath.index(recover_node)
                    if rec_idx >= len(tpath) - 1:
                        # 回收点已经是最后一个点（通常就是 hub），无尾部可截断
                        continue

                    end_node = tpath[-1]
                    tail_nodes = tpath[rec_idx + 1:-1]  # 不包括最终的 hub

                    # 把尾部中的客户节点也加入“待重构池”
                    for tn in tail_nodes:
                        if self._is_customer_node(tn):
                            removed_customers.add(tn)

                    # 真正截断：保持 recover_node 和最后的 hub
                    new_path = tpath[:rec_idx + 1]
                    if new_path[-1] != end_node:
                        new_path.append(end_node)
                    carrier_truck["path"] = new_path
                    touched_trucks.add(carrier_truck.get("id"))

        # ===== 3. 返回信息，供 ALNS destroy 算子使用 =====
        return {
            "removed_customers": sorted(removed_customers),
            "removed_drones": sorted(removed_drones),
            "touched_trucks": sorted(touched_trucks),
        }

    # ---------- 目标函数 ----------
    def objective(self):
        self.compute_route_metrics()

        def _truck_is_effectively_used(truck_route) -> bool:
            # 1) 车自己是否访问了客户节点（排除首尾 hub）
            for n in truck_route.get("path", [])[1:-1]:
                if self._is_customer_node(n):
                    return True

            # 2) 是否作为载体承载了“服务客户”的无人机
            tid = truck_route.get("id")
            for dr in self.routes:
                if dr.get("type") != "drone":
                    continue
                if dr.get("carrier") != tid:
                    continue
                # 无人机中间段是否有客户
                dpath = dr.get("path", [])
                for n in dpath[1:-1]:
                    if self._is_customer_node(n):
                        return True
            return False

        total = 0.0
        for r in self.routes:
            vtype = r["type"]

            # 距离成本：有距离才会产生（空车 distance=0 本来就不加）
            total += self.data.distance_cost.get(vtype, 0.0) * r.get("distance", 0.0)

            # 固定成本：空 truck 不计
            if vtype == "truck":
                if _truck_is_effectively_used(r):
                    total += self.data.fixed_costs.get(vtype, 0.0)
            else:
                total += self.data.fixed_costs.get(vtype, 0.0)

            # 等待罚则（你原样保留；空 truck waiting=0 一般也不会加）
            if vtype == "tractor":
                total += self.penalty_wait_tractor * r.get("waiting_time", 0.0)
            if vtype == "truck":
                total += self.penalty_wait_truck * r.get("waiting_time", 0.0)

        feasible, penalty, _ = self.check_feasibility_full()
        total += penalty
        self.cached_cost = total
        return total

    def pretty_print(self):
        self.compute_route_metrics()
        print("=== 当前解 ===")
        for r in self.routes:
            if r["type"] == "drone":
                print(f"[无人机-{r['id']}] {r.get('path', [])} | 距离:{r.get('distance',0):.1f}, 能耗:{r.get('energy',0):.1f}, 峰载:{r.get('peak_payload',0):.1f}, 起飞:{r.get('launch_time')}, 恢复锚:{r.get('recover_time')}")
            else:
                print(f"[{r['type']}-{r['id']}] {r.get('path', [])} | 距离:{r.get('distance',0):.1f}, 峰载:{r.get('load',0):.1f}, 等待:{r.get('waiting_time',0):.1f}, 迟到:{r.get('late_time',0):.1f}")
        if self.cached_cost is not None:
            print(f"目标值: {self.cached_cost:.2f}")
