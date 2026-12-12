# pdptw_state.py  —— 对齐无人机能耗口径版
# -*- coding: utf-8 -*-
import math
import random

INF_PENALTY = 100000.0
METER_TO_KM = 1.0 / 1000.0


def _to_km(dist: float) -> float:
    """
    尝试把距离统一成 km：
    - 若 dist 很大（>200），大概率是“米”，转 km
    - 否则认为本来就是 km（或你的欧氏/经纬度已被你当作 km 用）
    这是为了兼容你当前数据里可能同时存在“km 距离矩阵”和“m 距离矩阵”的情况。
    """
    dist = float(dist)
    return dist * METER_TO_KM if dist > 200.0 else dist


class PDPTWState:
    def __init__(self, data):
        self.data = data
        self.routes = []  # list of dicts
        self.cached_cost = None

        self.next_tractor_id = 0
        self.next_truck_id = 0
        self.next_drone_id = 0

        # penalties
        self.penalty_timewindow = 1000.0
        self.penalty_capacity = 1000.0
        self.penalty_missing = INF_PENALTY
        self.penalty_max_distance = 1000.0
        self.penalty_drone_mismatch = 10000.0
        self.penalty_wait_tractor = 10.0
        self.penalty_wait_truck = 10.0

        # 供无人机-卡车同步计算用（由 compute_route_metrics 填充）
        self._truck_time_index = {}  # key=(truck_id, node) -> (arr, dep, idx)

    # ===== 工具：判断是否客户节点 =====
    def _is_customer_node(self, node: int) -> bool:
        if node is None:
            return False
        if self.data.find_order_by_delivery_node(node):
            return True
        if self.data.find_order_by_pickup_node(node):
            return True
        return False

    # ===== 工具：删除一条无人机路线 =====
    def _remove_drone_route(self, drone_route):
        dr_id = drone_route.get("id")
        carrier = drone_route.get("carrier")

        if drone_route in self.routes:
            self.routes.remove(drone_route)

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
            vid = self.next_tractor_id
            self.next_tractor_id += 1
            r = {
                "type": "tractor",
                "id": vid,
                "path": [self.data.depot_id, self.data.trailer_depot_id],
                "waiting_time": 0.0,
            }
            self.routes.append(r)
            return r

        elif vtype == "truck":
            vid = self.next_truck_id
            self.next_truck_id += 1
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
            vid = self.next_drone_id
            self.next_drone_id += 1
            dtype = kwargs.get("drone_type", "default")
            carrier = kwargs.get("carrier")
            r = {
                "type": "drone",
                "id": vid,
                "path": [],
                "drone_type": dtype,
                "carrier": carrier,
                "launch_node": kwargs.get("launch_node"),
                "recover_node": kwargs.get("recover_node"),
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
        for c in data.containers.values():
            if node == c.get("origin") or node == c.get("assigned_hub"):
                return float(c.get("service_time", 0.0))

        did = data.find_order_by_delivery_node(node)
        if did:
            return float(data.orders["delivery"][did].get("service_time", 0.0))
        pid = data.find_order_by_pickup_node(node)
        if pid:
            return float(data.orders["pickup"][pid].get("service_time", 0.0))
        return 0.0

    def _time_window_of(self, node: int):
        data = self.data
        did = data.find_order_by_delivery_node(node)
        if did:
            return data.orders["delivery"][did].get("time_window")
        pid = data.find_order_by_pickup_node(node)
        if pid:
            return data.orders["pickup"][pid].get("time_window")
        return None

    def _shift_truck_timeline_after(self, truck_route, start_idx, delta):
        if delta <= 0:
            return
        arr = truck_route["arrival_times"]
        dep = truck_route["departure_times"]
        for k in range(start_idx, len(arr)):
            arr[k] += delta
            dep[k] += delta
            node_k = truck_route["path"][k]
            self._truck_time_index[(truck_route["id"], node_k)] = (arr[k], dep[k], k)

        truck_route["travel_time"] = dep[-1]
        truck_route["waiting_time"] = truck_route.get("waiting_time", 0.0) + delta

    def _get_unvisited_customers(self):
        data = self.data
        if hasattr(data, "customers_id") and data.customers_id:
            customer_nodes = set(map(int, data.customers_id))
        else:
            customer_nodes = {int(o["destination"]) for o in data.orders["delivery"].values()}
            customer_nodes |= {int(o["origin"]) for o in data.orders["pickup"].values()}

        visited_customers = set()
        for r in self.routes:
            for node in r.get("path", []):
                if node in customer_nodes:
                    visited_customers.add(int(node))

        return sorted(list(customer_nodes - visited_customers))

    # ---------- 路径度量 ----------
    def compute_route_metrics(self):
        data = self.data
        self._truck_time_index.clear()

        for r in self.routes:
            r.update({
                "distance": 0.0,
                "arrival_times": [],
                "departure_times": [],
                "travel_time": 0.0,
                "load": 0.0,
                "waiting_time": 0.0,
                "late_time": 0.0,
                "late_nodes": [],
                "energy": 0.0,          # === 无人机能耗（与 battery_capacity 同口径）===
                "payload": 0.0,
                "peak_payload": 0.0,
                "load_trace": [],
            })

        # === 先算拖拉机/卡车 ===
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

            deliveries_in_route, pickups_in_route = set(), set()
            for node in path:
                did = data.find_order_by_delivery_node(node)
                pid = data.find_order_by_pickup_node(node)
                if did:
                    deliveries_in_route.add(did)
                if pid:
                    pickups_in_route.add(pid)

            initial_delivery_load = sum(data.orders["delivery"][did]["weight"] for did in deliveries_in_route)
            cur_load = initial_delivery_load
            peak_load = cur_load
            load_trace = [("START", cur_load)]

            for i, node in enumerate(path):
                if i > 0:
                    prev = path[i - 1]
                    cur_t += tt[prev][node]
                    total_dist += float(data.dist_matrix[prev][node])

                tw = self._time_window_of(node)
                a = cur_t
                if tw:
                    if a < tw[0]:
                        waiting += (tw[0] - a)
                        a = tw[0]
                    if a > tw[1]:
                        late = a - tw[1]
                        late_sum += late
                        r["late_nodes"].append((node, late))

                s = self._service_time_at(node)
                cur_t = a + s
                arrival.append(a)
                departure.append(cur_t)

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

        # === 再算无人机（动态载荷 + 分段能耗）===
        for r in self.routes:
            if r["type"] != "drone":
                continue

            path = r.get("path", [])
            if len(path) < 2:
                continue

            dtype = r.get("drone_type", "default")
            d_speed = max(self.data.drone_speed.get(dtype, 1.0), 1e-6)
            battery = float(self.data.drone_battery.get(dtype, 0.0))
            capacity = float(self.data.drone_payload_capacity.get(dtype, float("inf")))

            launch_node = r.get("launch_node")
            recover_node = r.get("recover_node")
            carrier = r.get("carrier")

            launch_time = None
            if carrier is not None and launch_node is not None:
                info = self._truck_time_index.get((carrier, launch_node))
                if info:
                    launch_time = float(info[1])

            cur_t = 0.0 if launch_time is None else launch_time
            arrival, departure = [], []

            # 初始载荷 = 路径中所有 delivery 的重量之和（pickup 途中增加）
            cur_payload = 0.0
            for node in path[1:-1]:
                did = self.data.find_order_by_delivery_node(node)
                if did:
                    cur_payload += float(self.data.orders["delivery"][did]["weight"])

            peak_payload = cur_payload
            total_dist = 0.0

            # === 能耗：不再除以 battery；energy 直接与 battery_capacity 同量纲对比 ===
            # 你之前引用的 “0.217*payload + 0.185” 我保留为功耗/单位距离系数（近似模型）
            energy = 0.0

            for i in range(len(path)):
                node = path[i]

                if i > 0:
                    prev = path[i - 1]
                    seg_dist_raw = float(self.data.dist_matrix[prev][node])
                    seg_dist_km = _to_km(seg_dist_raw)

                    seg_time = seg_dist_raw / d_speed  # 时间口径仍按你当前 dist/speed
                    total_dist += seg_dist_raw
                    cur_t += seg_time

                    energy += (0.217 * cur_payload + 0.185) * seg_dist_km

                a = cur_t
                s = self._service_time_at(node)
                cur_t = a + s
                arrival.append(a)
                departure.append(cur_t)

                # 先送后取
                did = self.data.find_order_by_delivery_node(node)
                if did:
                    w = float(self.data.orders["delivery"][did]["weight"])
                    cur_payload = max(cur_payload - w, 0.0)
                pid = self.data.find_order_by_pickup_node(node)
                if pid:
                    w = float(self.data.orders["pickup"][pid]["weight"])
                    cur_payload += w

                peak_payload = max(peak_payload, cur_payload)
                r["_capacity_exceed"] = (cur_payload > capacity + 1e-9)

            recover_time = None
            if carrier is not None and recover_node is not None:
                info2 = self._truck_time_index.get((carrier, recover_node))
                if info2:
                    recover_time = info2[0]

            r.update({
                "distance": total_dist,
                "arrival_times": arrival,
                "departure_times": departure,
                "travel_time": (departure[-1] - (launch_time if launch_time is not None else arrival[0])),
                "energy": energy,
                "payload": None,
                "peak_payload": peak_payload,
                "launch_time": launch_time,
                "recover_time": recover_time,
            })

    # ---------- 可行性检查 ----------
    def check_feasibility_full(self):
        data = self.data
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
            "timewindow_violations": [],
            "capacity_violations": [],
            "distance_violations": [],
            "drone_violations": [],
            "floor_violations": [],
        }

        unvisited = self._get_unvisited_customers()
        detail["unvisited_customers"] = unvisited
        if unvisited:
            feasible = False
            penalty += self.penalty_missing * len(unvisited)

        for r in self.routes:
            late_sum = float(r.get("late_time", 0.0))
            if late_sum > 0:
                feasible = False
                penalty += self.penalty_timewindow * late_sum
                for node, late in r.get("late_nodes", []):
                    detail["timewindow_violations"].append((r["type"], r["id"], node, late))

        for r in self.routes:
            if r["type"] == "truck" and r.get("load", 0.0) > self.data.truck_capacity:
                feasible = False
                over = r["load"] - self.data.truck_capacity
                detail["capacity_violations"].append((r["id"], r["load"], self.data.truck_capacity))
                penalty += self.penalty_capacity * over

        for r in self.routes:
            maxd = self.data.max_distance.get(r["type"]) or None
            if maxd and r.get("distance", 0.0) > maxd:
                feasible = False
                detail["distance_violations"].append((r["id"], r["distance"], maxd))
                penalty += self.penalty_max_distance * (r["distance"] - maxd)

        # === 无人机：电量/载荷/同步/一致性 ===
        for r in self.routes:
            if r["type"] != "drone":
                continue
            dtype = r.get("drone_type", "default")

            if r.get("energy", 0.0) > float(self.data.drone_battery.get(dtype, 0.0)) + 1e-9:
                feasible = False
                detail["drone_violations"].append((r["id"], "energy_exceed"))
                penalty += self.penalty_drone_mismatch

            if r.get("peak_payload", 0.0) > float(self.data.drone_payload_capacity.get(dtype, 0.0)) + 1e-9:
                feasible = False
                detail["drone_violations"].append((r["id"], "payload_exceed"))
                penalty += self.penalty_drone_mismatch

            path = r.get("path", [])
            recover_node = r.get("recover_node")
            if recover_node is not None and (len(path) == 0 or path[-1] != recover_node):
                feasible = False
                detail["drone_violations"].append((r["id"], "recover_node_mismatch"))
                penalty += self.penalty_drone_mismatch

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

            carrier_recover = self._truck_time_index.get((carrier, recover_node))
            if carrier_recover is None:
                feasible = False
                detail["drone_violations"].append((r["id"], "carrier_path_missing_recover"))
                penalty += self.penalty_drone_mismatch
                continue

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

            drone_finish_time = r["departure_times"][-1] if r.get("departure_times") else None
            if (drone_finish_time is None) or (drone_finish_time < launch_time):
                feasible = False
                detail["drone_violations"].append((r["id"], "invalid_flight_time"))
                penalty += self.penalty_drone_mismatch
                continue

            rec_arr, rec_dep, rec_idx = carrier_recover

            if rec_arr <= drone_finish_time <= rec_dep:
                pass
            elif drone_finish_time < rec_arr:
                wait_delta = rec_arr - drone_finish_time
                r["departure_times"][-1] += wait_delta
                r["travel_time"] += wait_delta
                r["loiter_time"] = r.get("loiter_time", 0.0) + wait_delta
            else:
                wait_delta = drone_finish_time - rec_dep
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
                self._shift_truck_timeline_after(truck_route, rec_idx, wait_delta)

        # floor=1 只能无人机服务（你原逻辑里 served_by 没填，这里先保持不改动）
        return feasible, penalty, detail

    # ---------- 目标函数 ----------
    def objective(self):
        self.compute_route_metrics()

        total = 0.0
        for r in self.routes:
            vtype = r["type"]
            total += self.data.distance_cost.get(vtype, 0.0) * r.get("distance", 0.0)
            total += self.data.fixed_costs.get(vtype, 0.0)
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
                print(
                    f"[无人机-{r['id']}] {r.get('path', [])} | "
                    f"距离:{r.get('distance',0):.1f}, 能耗:{r.get('energy',0):.3f}, "
                    f"峰载:{r.get('peak_payload',0):.1f}, 起飞:{r.get('launch_time')}, 恢复锚:{r.get('recover_time')}"
                )
            else:
                print(
                    f"[{r['type']}-{r['id']}] {r.get('path', [])} | "
                    f"距离:{r.get('distance',0):.1f}, 峰载:{r.get('load',0):.1f}, "
                    f"等待:{r.get('waiting_time',0):.1f}, 迟到:{r.get('late_time',0):.1f}"
                )
        if self.cached_cost is not None:
            print(f"目标值: {self.cached_cost:.2f}")

    def cascade_remove_from_truck(self, truck_id: int, cur_idx: int):
        """
        级联删除：
        - 从 truck_id 的卡车路径中删除 cur_idx 位置的客户节点（不允许删首尾仓库/Hub）
        - 若该节点影响到该卡车携带的无人机任务（节点在无人机路径中，或作为 launch/recover 锚点），
          则删除对应无人机，并把无人机路径中的客户节点一起计入 removed_customers。
        返回：
            {
              "removed_customers": [...],
              "removed_drones": [...]
            }
        """
        # 1) 找到卡车
        truck = None
        for r in self.routes:
            if r.get("type") == "truck" and r.get("id") == truck_id:
                truck = r
                break
        if truck is None:
            return {"removed_customers": [], "removed_drones": []}

        path = truck.get("path", [])
        if not path or cur_idx <= 0 or cur_idx >= len(path) - 1:
            # 不删首尾
            return {"removed_customers": [], "removed_drones": []}

        removed_customers = set()
        removed_drones = []

        target_node = path[cur_idx]

        # 2) 先删卡车上的目标客户（若它确实是客户）
        if self._is_customer_node(target_node):
            removed_customers.add(int(target_node))
            del path[cur_idx]

        # 如果删完路径太短，修复成 hub->hub
        if len(path) < 2:
            hub = self.data.hub_id or self.data.depot_id
            truck["path"] = [hub, hub]
            path = truck["path"]

        # 3) 级联：删受影响的无人机
        #    条件：该无人机属于这辆卡车，且：
        #    - target_node 在无人机 path 中（包括中间客户），或
        #    - target_node 是 launch_node / recover_node
        to_remove = []
        for r in self.routes:
            if r.get("type") != "drone":
                continue
            if r.get("carrier") != truck_id:
                continue

            dpath = r.get("path", [])
            launch = r.get("launch_node")
            recover = r.get("recover_node")

            affected = False
            if target_node == launch or target_node == recover:
                affected = True
            elif dpath and (target_node in dpath):
                affected = True

            if affected:
                to_remove.append(r)

        for dr in to_remove:
            # 把无人机服务的客户都加入 removed_customers
            dpath = dr.get("path", [])
            for n in dpath[1:-1]:
                if self._is_customer_node(n):
                    removed_customers.add(int(n))

            removed_drones.append(dr.get("id"))
            self._remove_drone_route(dr)

        # 4) 清一下缓存，避免 objective 复用旧值
        self.cached_cost = None

        return {
            "removed_customers": sorted(list(removed_customers)),
            "removed_drones": removed_drones
        }
