# initial_solution.py
# -*- coding: utf-8 -*-
"""
初始解生成（按论文思路 + 稳健实现）：
Phase-0: Tractor——每箱一拖，origin -> 最近hub -> 回仓
Phase-1: Truck——最近邻候选 + “全位置最便宜可行插入”（不制造新增迟到/不超容），插不动就开新车
Phase-2: Drone——优先把卡车所有客户点插入(保守插入法：求和路径上所有客户点的取送货质量)无人机，若一架无人机不足够插入则新加一架无人机。
"""

from copy import deepcopy
from pdptw_state import PDPTWState

# =========================
# ====== 公共小工具 ======
# =========================
def _is_customer_node(data, node):
    if node is None:
        return False
    return bool(data.find_order_by_delivery_node(node) or data.find_order_by_pickup_node(node))


def _node_weight_pick_upper_bound(data, node):
    """用于卡车容量快速粗滤：以该节点的“取货重量”作为容量上界检查。"""
    w_pick = 0.0
    pid = data.find_order_by_pickup_node(node)
    if pid:
        w_pick = float(data.orders["pickup"][pid]["weight"])
    return max(w_pick, 0.0)


def _node_floor(data, node):
    info = None
    did = data.find_order_by_delivery_node(node)
    if did:
        info = data.orders["delivery"][did]
    pid = data.find_order_by_pickup_node(node)
    if pid:
        info = data.orders["pickup"][pid]
    return int(info.get("floor", 0)) if info else 0


def _all_customer_nodes(data):
    s = set()
    for o in data.orders["delivery"].values():
        s.add(int(o["destination"]))
    for o in data.orders["pickup"].values():
        s.add(int(o["origin"]))
    return sorted(s)


def _drone_type_for(data, w):
    """选择能承载重量 w 的无人机类型（简单策略：第一个容量 >= w 的类型）。"""
    for dtype, cap in data.drone_payload_capacity.items():
        if w <= cap + 1e-9:
            return dtype
    return None


def _node_weight_total(data, node):
    """该客户点送+取的总重量（保守，用于无人机载荷/能耗核算）。"""
    w = 0.0
    did = data.find_order_by_delivery_node(node)
    if did:
        w += float(data.orders["delivery"][did]["weight"])
    pid = data.find_order_by_pickup_node(node)
    if pid:
        w += float(data.orders["pickup"][pid]["weight"])
    return w


def _nearest_hub_for(data, node):
    """找离 node 最近的 hub；支持 data.hubs 或 data.hub_id。"""
    hubs = []
    if hasattr(data, "hubs") and data.hubs:
        hubs = list(data.hubs.keys())
    elif getattr(data, "hub_id", None) is not None:
        hubs = [data.hub_id]
    else:
        return None
    return min(hubs, key=lambda h: data.dist_matrix[node][h])


# ===============================
# ====== Phase-0: Tractors ======
# ===============================
def _phase0_build_tractors(state, data):
    """
    对每个集装箱 cid：
      depot -> trailer_depot -> origin -> assigned_hub -> trailer_depot -> depot
    并把 assigned_hub 写回 data.containers[cid]["assigned_hub"] 便于后续使用。
    """
    if not getattr(data, "containers", None):
        return

    for cid, info in data.containers.items():
        origin = int(info["origin"])
        dest_hub = info.get("assigned_hub")
        if dest_hub is None:
            dest_hub = _nearest_hub_for(data, origin) or data.hub_id
            info["assigned_hub"] = dest_hub

        tr = state.new_vehicle("tractor")
        depot = data.depot_id
        tdep = data.trailer_depot_id
        tr["path"] = [depot, tdep, origin, dest_hub, tdep, depot]

    # 先跑度量，为后续时序锚定与对齐提供索引
    state.compute_route_metrics()


# ===========================================
# ====== Phase-1: Trucks（可行插入法） ======
# ===========================================
def _cheapest_feasible_insertion(state, truck, candidates, lateness_tol=0.0):
    """
    在 truck 路径的所有位置里，为 candidates 里任一节点找“可行且增量目标最小”的插入。
    可行=不引入新的容量超标、且本车新增迟到 <= lateness_tol。
    返回 (best_node, best_pos) 或 (None, None)。
    """
    data = state.data
    path = truck["path"]
    base_obj = state.objective() if state.cached_cost is None else state.cached_cost

    # 记录当前卡车的迟到与容量（便于比较“新增迟到/容量是否恶化”）
    state.compute_route_metrics()
    base_late = float(truck.get("late_time", 0.0))
    base_over_cap = (truck.get("load", 0.0) > data.truck_capacity)

    best_tuple = (None, None, float("inf"))  # (node, pos, obj)

    # 遍历候选点与所有插入位置
    for node in candidates:
        # 重量上界粗滤（仅用取货重量）
        if _node_weight_pick_upper_bound(data, node) > data.truck_capacity:
            continue

        # 插入区间：[1, len(path)] 之间，在末尾 hub 前插入
        end_pos = max(1, len(path))
        for pos in range(1, end_pos):
            tmp_path = path[:pos] + [node] + path[pos:]

            # 试插
            backup = list(path)
            truck["path"] = tmp_path

            obj = state.objective()  # 会触发 metrics + 可行性检查

            # 取回试插后的该车指标
            state.compute_route_metrics()
            new_late = float(truck.get("late_time", 0.0))
            new_over_cap = (truck.get("load", 0.0) > data.truck_capacity)

            # 恢复
            truck["path"] = backup
            state.cached_cost = base_obj  # 回滚缓存

            # 硬过滤：不允许容量超标；不允许新增迟到（或超容忍）
            if new_over_cap and not base_over_cap:
                continue
            if new_late - base_late > lateness_tol + 1e-9:
                continue

            if obj < best_tuple[2]:
                best_tuple = (node, pos, obj)

    return best_tuple[0], best_tuple[1]


def _phase1_build_truck_routes(state, data, prefer_floor1_for_drones=True):
    """
    生成若干卡车主路（hub -> ... -> hub）：
    - 每辆车反复做“全位置最便宜可行插入”
    - 若本车已无法插入任一点，则开新车
    """
    remaining = set(_all_customer_nodes(data))

    while remaining:
        tr = state.new_vehicle("truck")
        # 若 PDPTWState 默认没设置 path，这里兜底
        if not tr.get("path"):
            depot = getattr(data, "hub_id", None) or getattr(data, "depot_id", None)
            if depot is None:
                raise RuntimeError("缺少 hub/depot，无法构造卡车路径。")
            tr["path"] = [depot, depot]

        while True:
            # 优先跳过 floor=1，留给无人机
            cand = [n for n in remaining if not (prefer_floor1_for_drones and _node_floor(data, n) == 1)]
            if not cand:
                cand = list(remaining)

            node, pos = _cheapest_feasible_insertion(
                state, tr, cand,
                lateness_tol=0.0  # 初解阶段严格不制造新的迟到
            )
            if node is None:
                # 这辆车插不动了，结束本车
                # 若这辆车没装任何客户（只 hub->hub），强行装一个最近点避免死锁
                if len(tr["path"]) <= 2 and remaining:
                    seed = min(remaining, key=lambda n: data.dist_matrix[tr["path"][0]][n])
                    tr["path"].insert(1, seed)
                    remaining.remove(seed)
                # 确保以 hub 收尾
                hub = tr["path"][0]
                if tr["path"][-1] != hub:
                    tr["path"].append(hub)
                break

            # 真插
            tr["path"].insert(pos, node)
            remaining.remove(node)

# ==========================================
# ====== Phase-2: Drone-lifting  ======
# ==========================================
def _phase2_lift_to_drones(state, data):
    """
    Drone-lifting（多客户版本）：
    - 在卡车路径中识别连续的客户段 [c1..ck]，
      使用该段前一个节点作为 launch，后一个节点作为 recover；
    - 尝试把整段 [c1..ck] 抽升给一条无人机路径：
         drone.path = [launch, c1, ..., ck, recover]
    - 只在“目标下降或卡车迟到下降”时接受；
    - 保留锚点（launch/recover），避免后续再动这些锚点；
    - 回合末做一次清理，凡锚点不在载体路径上的无人机全部回滚。
    """
    improved = True
    while improved:
        improved = False
        state.compute_route_metrics()

        for tr in [r for r in state.routes if r["type"] == "truck"]:
            path = tr["path"]
            if len(path) <= 3:
                continue

            # 本车回合内保留的锚点（不允许被抽走）
            anchor_reserved = set()

            i = 1
            while i < len(path) - 1:
                # 跳过非客户点
                if not _is_customer_node(data, path[i]):
                    i += 1
                    continue

                # 从 i 开始，向后扩展“连续客户段”，同时受无人机载重约束限制
                start = i
                end = i
                best_end = None
                best_dtype = None

                while end < len(path) - 1 and _is_customer_node(data, path[end]):
                    block_nodes = path[start:end + 1]

                    # 1) 估算峰值载重（保守）：该段所有节点送+取的总和
                    w_total = sum(_node_weight_total(data, n) for n in block_nodes)
                    dtype = _drone_type_for(data, w_total)
                    if dtype is None:
                        # 没有任何一种无人机能承载这段载重，直接停
                        break

                    # 2) 估算该段完整无人机航程的距离：
                    #    seq = [launch, c1, ..., ck, recover]
                    launch_node = path[start - 1]
                    recover_node = path[end + 1]
                    seq = [launch_node] + block_nodes + [recover_node]

                    total_dist = 0.0
                    for u, v in zip(seq, seq[1:]):
                        total_dist += data.dist_matrix[u][v]

                    # 3) 能耗估计（与 pdptw_state 中的公式保持一致，上界估算）
                    battery = data.drone_battery.get(dtype, float("inf"))
                    energy_est = 0.5 * w_total + 0.18 * total_dist

                    # 如果预计已经超电，不能再扩展这段，直接停
                    if energy_est > battery + 1e-9:
                        break

                    # 通过载重 + 电量检查，这个 end 是当前“可行的最长段”
                    best_end = end
                    best_dtype = dtype
                    end += 1

                # 这段客户一个都装不上无人机
                if best_end is None:
                    i += 1
                    continue

                end = best_end
                block_nodes = path[start:end + 1]
                launch_node = path[start - 1]
                recover_node = path[end + 1]

                # 锚点不能被多次占用
                if (launch_node in anchor_reserved) or (recover_node in anchor_reserved):
                    i = end + 1
                    continue

                # 载体挂载无人机数量限制
                if len(tr.get("carried_drones", [])) >= tr.get("max_drones", data.max_drones_per_truck):
                    i = end + 1
                    continue

                # --- 基线 ---
                base_obj = state.objective() if state.cached_cost is None else state.cached_cost
                state.compute_route_metrics()
                base_tr_late = float(tr.get("late_time", 0.0))

                # --- 尝试下放整段 block_nodes ---
                drone = state.new_vehicle(
                    "drone",
                    drone_type=best_dtype,
                    carrier=tr["id"],
                    launch_node=launch_node,
                    recover_node=recover_node
                )
                # 无人机路径：launch + 一串客户 + recover
                drone["path"] = [launch_node] + block_nodes + [recover_node]

                # 从卡车路径中删除这一段客户
                removed_block = path[start:end + 1]
                del path[start:end + 1]  # path 结构发生变化

                # 评估新解
                new_obj = state.objective()
                state.compute_route_metrics()
                new_tr_late = float(tr.get("late_time", 0.0))

                accept = (new_obj + 1e-9 < base_obj) or (new_tr_late + 1e-9 < base_tr_late)
                if accept:
                    improved = True
                    anchor_reserved.add(launch_node)
                    anchor_reserved.add(recover_node)

                    # 继续从 recover 之后的位置扫描
                    try:
                        idx_recover = path.index(recover_node)
                        i = idx_recover + 1
                    except ValueError:
                        # 极小概率 recover 不在路径中，退一步从 start 继续
                        i = start
                    continue
                else:
                    # 回滚：还原卡车路径与无人机
                    path[start:start] = removed_block
                    state.routes.remove(drone)
                    if drone["id"] in tr.get("carried_drones", []):
                        tr["carried_drones"].remove(drone["id"])
                    i = end + 1

        # —— 回合末清理：凡锚点不在载体路径上的无人机全部回滚 ——
        _sanitize_drones(state)

def _sanitize_drones(state):
    """
    若发现任一无人机的 launch/recover 有任一不在 carrier 当前路径：
      - 把中间所有客户节点插回 carrier 的 recover 之前（保持原顺序）；
      - 删除该无人机。
    """
    data = state.data
    to_remove = []
    # 为快速定位卡车路径
    truck_paths = {r["id"]: r["path"] for r in state.routes if r["type"] == "truck"}

    for r in state.routes:
        if r.get("type") != "drone":
            continue
        carrier = r.get("carrier")
        launch = r.get("launch_node")
        recover = r.get("recover_node")
        path = r.get("path", [])

        tpath = truck_paths.get(carrier)
        if not tpath or len(path) < 3:
            to_remove.append(r)
            continue

        # 必须同时包含 launch 和 recover（同一载体）
        if (launch not in tpath) or (recover not in tpath):
            to_remove.append(r)

    # 回滚这些无人机
    for dr in to_remove:
        carrier = dr.get("carrier")
        recover = dr.get("recover_node")
        dpath = dr.get("path", [])

        # 中间所有“客户节点”（排除首尾的锚点）
        customer_nodes = []
        for n in dpath[1:-1]:
            # 利用 PDPTWState 的工具判断客户节点
            if state._is_customer_node(n):
                customer_nodes.append(n)

        # 找到对应卡车
        truck = None
        for _tr in state.routes:
            if _tr.get("type") == "truck" and _tr.get("id") == carrier:
                truck = _tr
                break

        if truck and customer_nodes:
            tpath = truck["path"]
            # 尝试在 recover 之前插回整段客户
            try:
                j = tpath.index(recover)
            except ValueError:
                # 若找不到 recover，就插到末尾 hub 前
                j = len(tpath) - 1

            insert_pos = max(1, j)
            for n in customer_nodes:
                tpath.insert(insert_pos, n)
                insert_pos += 1  # 保持相对顺序

        # 删无人机
        if dr in state.routes:
            state.routes.remove(dr)
        if truck and dr.get("id") in truck.get("carried_drones", []):
            truck["carried_drones"].remove(dr["id"])

    # 更新度量
    state.compute_route_metrics()

# ==================================
# ====== 主入口：构建初始解 ======
# ==================================
def build_initial_solution(data, prefer_floor1_for_drones=True):
    """
    论文式两阶段初解 + Phase-0 拖拉机：
    Phase-0: 每箱一拖，origin->最近hub->回仓
    Phase-1: 卡车“全位置最便宜可行插入”（不开迟到/不超容；插不动就开新车）
    Phase-2: Drone-lifting（只接受目标下降或卡车迟到下降）
    """
    state = PDPTWState(data)

    # Phase-0: tractors
    _phase0_build_tractors(state, data)

    # Phase-1: trucks
    _phase1_build_truck_routes(state, data, prefer_floor1_for_drones)

    # Phase-2: drones
    _phase2_lift_to_drones(state, data)

    # 触发一次目标计算，完成时序/等待对齐
    state.objective()
    return state

if __name__ == "__main__":
    from problem_def import PDPTWInstance
    print("开始读取数据...")
    data = PDPTWInstance(json_path=r"200顾客\pdptw_drones_instance_002.json")
    print(f"📦 Loaded instance: {len(data.containers)} containers, "
          f"{len(getattr(data, 'customers_id', []))} customers, "
          f"{len(data.hub_ids)} hubs, "
          f"{len(data.port_ids)} ports.")

    print("读取完成，开始构建初始解...")

    state = build_initial_solution(data, prefer_floor1_for_drones=True)
    print("初始解已构建，如下：")

    feasible, penalty, detail = state.check_feasibility_full()
    print("Feasible:", feasible)
    print("Penalty:", penalty)
    print("Detail:", detail)

    # === 新增：计算并打印目标值 ===
    obj = state.objective()
    print(f"Objective = {obj:.4f}")

    for r in state.routes:
        if r["type"] == "drone":
            print(
                f"[无人机-{r['id']}] {r.get('path', [])} | 距离:{r.get('distance', 0):.1f}, 能耗:{r.get('energy', 0):.1f}, 峰载:{r.get('peak_payload', 0):.1f}, 起飞:{r.get('launch_time')}, 恢复锚:{r.get('recover_time')}")
        else:
            print(
                f"[{r['type']}-{r['id']}] {r.get('path', [])} | 距离:{r.get('distance', 0):.1f}, 峰载:{r.get('load', 0):.1f}, 等待:{r.get('waiting_time', 0):.1f}, 迟到:{r.get('late_time', 0):.1f}")
