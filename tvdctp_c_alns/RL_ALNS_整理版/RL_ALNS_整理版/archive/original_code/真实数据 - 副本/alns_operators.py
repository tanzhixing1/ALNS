# alns_operators.py
# -*- coding: utf-8 -*-
"""
ALNS 算子模块：
- 小工具：_is_customer_node
- Destroy: destroy_random_customers
- Repair:  repair_greedy
- Acceptance: accept_or_not
"""
# alns_operators.py
import math
import random
from copy import deepcopy        # 新增
from typing import List

from pdptw_state import PDPTWState


# ===========================
# 小工具
# ===========================
def _is_customer_node(data, node: int) -> bool:
    """
    判断一个节点是否是顾客节点（有送货或取货订单）。
    """
    if node is None:
        return False
    if data.find_order_by_delivery_node(node):
        return True
    if data.find_order_by_pickup_node(node):
        return True
    return False

def _node_floor(data, node: int) -> int:
    """返回该节点所在订单的楼层（delivery / pickup 优先级都一样）"""
    if node is None:
        return 0
    did = data.find_order_by_delivery_node(node)
    if did:
        return int(data.orders["delivery"][did].get("floor", 0))
    pid = data.find_order_by_pickup_node(node)
    if pid:
        return int(data.orders["pickup"][pid].get("floor", 0))
    return 0


def _node_weight_total(data, node: int) -> float:
    """该客户点送+取的总重量（保守，用于无人机载荷/能耗核算）。"""
    w = 0.0
    did = data.find_order_by_delivery_node(node)
    if did:
        w += float(data.orders["delivery"][did]["weight"])
    pid = data.find_order_by_pickup_node(node)
    if pid:
        w += float(data.orders["pickup"][pid]["weight"])
    return w

def _node_deliver_pickup(data, node: int) -> tuple[float, float]:
    """返回 (delivery_weight, pickup_weight)。没有则为 0。"""
    dw = 0.0
    pw = 0.0
    did = data.find_order_by_delivery_node(node)
    if did:
        dw = float(data.orders["delivery"][did]["weight"])
    pid = data.find_order_by_pickup_node(node)
    if pid:
        pw = float(data.orders["pickup"][pid]["weight"])
    return dw, pw

def _drone_path_energy_and_peak(data, path: list[int], dtype: str) -> tuple[float, float, float]:
    """
    按你的能耗公式计算：
      energy += (0.217*cur_payload + 0.185) * (seg_dist / drone_battery[dtype])
    并返回 (total_dist, energy, peak_payload)

    说明：
    - path 形如 [launch, c1, c2, ..., recover]
    - payload 演化：初始载货 = sum(delivery weights of all customers in path)
      每到一个客户点：先完成 delivery (payload -= dw)，再完成 pickup (payload += pw)
      （如果你的业务顺序相反，把顺序对调即可）
    """
    d_speed = getattr(data, "drone_speed", 1.0)  # 速度只影响时间；这里不硬依赖
    bat = float(data.drone_battery.get(dtype, 0.0))
    if bat <= 0:
        return 0.0, float("inf"), float("inf")

    # 只统计中间客户点
    custs = path[1:-1]
    deliveries = {}
    pickups = {}
    for n in custs:
        dw, pw = _node_deliver_pickup(data, n)
        deliveries[n] = dw
        pickups[n] = pw

    # 初始载货：把所有要送的货先带上
    cur_payload = sum(deliveries.values())
    peak_payload = cur_payload

    total_dist = 0.0
    energy = 0.0

    for i in range(1, len(path)):
        prev = path[i - 1]
        node = path[i]
        seg_dist = data.dist_matrix[prev][node]
        total_dist += seg_dist

        # 飞行段能耗（使用飞行该段时的当前载重）
        energy += (0.217 * cur_payload + 0.185) * (seg_dist / bat)

        # 到达 node 后更新载重（只有客户点才更新；recover 不更新）
        if i < len(path) - 1:
            cur_payload -= deliveries.get(node, 0.0)
            cur_payload += pickups.get(node, 0.0)
            if cur_payload > peak_payload:
                peak_payload = cur_payload

    return total_dist, energy, peak_payload

def _drone_type_for(data, w: float):
    """选择能承载重量 w 的无人机类型（简单策略：第一个容量 >= w 的类型）"""
    for dtype, cap in data.drone_payload_capacity.items():
        if w <= cap + 1e-9:
            return dtype
    return None

def _collect_truck_customers(state: PDPTWState):
    """收集所有卡车路径上的客户节点 (truck_route, idx, node) 列表。"""
    data = state.data
    triples = []
    for tr in state.routes:
        if tr.get("type") != "truck":
            continue
        path = tr.get("path", [])
        for idx, n in enumerate(path):
            # 不强制排除首尾 hub，因为实例里 hub 一般非 customer
            if _is_customer_node(data, n):
                triples.append((tr, idx, n))
    return triples

# ============================================================
#  Destroy Operator
# ============================================================
def destroy_random_customers(state: PDPTWState,
                             rng: random.Random,
                             remove_ratio: float = 0.1) -> List[int]:
    """
    在所有卡车路径中，收集客户节点，随机删掉其中一部分。
    返回：本轮被删除的“客户节点 id 列表”（不考虑级联，无人机不动）。
    """
    data = state.data

    # 1) 收集所有 truck 上的客户节点
    all_customer_nodes = []
    truck_routes = [r for r in state.routes if r["type"] == "truck"]
    for tr in truck_routes:
        path = tr["path"]
        for n in path[1:-1]:  # 排除首尾 hub
            if _is_customer_node(data, n):
                all_customer_nodes.append((tr, n))

    if not all_customer_nodes:
        return []

    # 2) 决定要删多少个（按“不同节点”的比例）
    unique_nodes = list({n for _, n in all_customer_nodes})
    k = max(1, int(len(unique_nodes) * remove_ratio))
    k = min(k, len(unique_nodes))

    removed_nodes = rng.sample(unique_nodes, k)

    # 3) 从路径中真正删掉这些节点
    for tr in truck_routes:
        old_path = tr["path"]
        new_path = []
        for idx, n in enumerate(old_path):
            # 首尾 hub 保留；中间的若在 removed_nodes 中则删除
            if idx == 0 or idx == len(old_path) - 1:
                new_path.append(n)
            else:
                if n not in removed_nodes:
                    new_path.append(n)
        # 避免路径退化
        if len(new_path) < 2:
            hub = data.hub_id or data.depot_id
            new_path = [hub, hub]
        tr["path"] = new_path

    return removed_nodes

def destroy_greedy_customers(state: PDPTWState,
                             rng: random.Random,
                             remove_ratio: float = 0.1) -> List[int]:
    """
    贪心删除：
    每轮枚举所有可删客户节点，尝试在 copy 上删除该点，比较 objective，
    选使目标值最小的那个真正删除。重复，直到删掉给定比例。
    """
    data = state.data
    triples = _collect_truck_customers(state)
    if not triples:
        return []

    unique_nodes = sorted({n for (_, _, n) in triples})
    k = max(1, int(len(unique_nodes) * remove_ratio))
    k = min(k, len(unique_nodes))

    removed_nodes: List[int] = []

    for _ in range(k):
        # 候选集中去掉已删除的
        candidates = [n for n in unique_nodes if n not in removed_nodes]
        if not candidates:
            break

        best_node = None
        best_cost = float("inf")

        # 逐个候选试删
        for node in candidates:
            tmp_state = deepcopy(state)
            for tr in tmp_state.routes:
                # if tr.get("type") != "truck":
                #     continue
                path = tr.get("path", [])
                if node in path:
                    new_path = [x for x in path if x != node]
                    if len(new_path) < 2:
                        hub = data.hub_id or data.depot_id
                        new_path = [hub, hub]
                    tr["path"] = new_path

            cost = tmp_state.objective()
            if cost < best_cost:
                best_cost = cost
                best_node = node

        if best_node is None:
            break

        # 在真实 state 上删除 best_node
        for tr in state.routes:
            # if tr.get("type") != "truck":
            #     continue
            path = tr.get("path", [])
            if best_node in path:
                new_path = [x for x in path if x != best_node]
                if len(new_path) < 2:
                    hub = data.hub_id or data.depot_id
                    new_path = [hub, hub]
                tr["path"] = new_path

        removed_nodes.append(best_node)

    return removed_nodes

def destroy_related_customers(state: PDPTWState,
                              rng: random.Random,
                              remove_ratio: float = 0.1) -> List[int]:
    """
    相关性删除：
    - 随机挑一个 seed 客户；
    - 其它客户按与 seed 的距离从小到大排序；
    - 取前 k 个一起删掉。
    """
    data = state.data
    triples = _collect_truck_customers(state)
    if not triples:
        return []

    unique_nodes = sorted({n for (_, _, n) in triples})
    if not unique_nodes:
        return []

    k = max(1, int(len(unique_nodes) * remove_ratio))
    k = min(k, len(unique_nodes))

    seed = rng.choice(unique_nodes)

    def dist(a, b):
        return data.dist_matrix[a][b]

    sorted_nodes = sorted(unique_nodes,
                          key=lambda n: dist(seed, n))

    removed_nodes = sorted_nodes[:k]

    # 真正从路径里删
    for tr in state.routes:
        if tr.get("type") != "truck":
            continue
        path = tr.get("path", [])
        new_path = []
        for idx, n in enumerate(path):
            if n in removed_nodes and _is_customer_node(data, n):
                continue
            new_path.append(n)
        if len(new_path) < 2:
            hub = data.hub_id or data.depot_id
            new_path = [hub, hub]
        tr["path"] = new_path

    return removed_nodes

def destroy_cascade_random(state: PDPTWState,
                           rng: random.Random,
                           remove_ratio: float = 0.1) -> list[int]:
    """
    级联随机删除：
      - 随机选若干 (truck, idx, node) 作为种子；
      - 调用 state.cascade_remove_from_truck 做级联删除；
      - 合并所有被删的 customer，返回给 Repair 算子处理。
    """
    triples = _collect_truck_customers(state)
    if not triples:
        return []

    unique_nodes = sorted({n for (_, _, n) in triples})
    k = max(1, int(len(unique_nodes) * remove_ratio))
    k = min(k, len(unique_nodes))

    removed_customers = set()

    # 随机选 k 个客户作为“种子”
    seeds = rng.sample(triples, k)  # (truck_route, idx, node)

    for tr, idx, node in seeds:
        # idx 对应的是当前 state 中该 truck 的位置
        truck_id = tr["id"]
        # 为了稳妥，重新在当前路径里找一遍 node 的索引
        path = tr["path"]
        if node not in path:
            continue
        cur_idx = path.index(node)

        info = state.cascade_remove_from_truck(truck_id, cur_idx)
        for c in info["removed_customers"]:
            removed_customers.add(c)

    return sorted(removed_customers)

# ============================================================
#  Repair Operator
# ============================================================
def repair_greedy(state: PDPTWState, removed_nodes, rng: random.Random | None = None):
    """
    贪心修复：对每个被删除的客户节点 node，
    同时在：
      1) 所有卡车路径的所有插入位置上尝试 truck 插入；
      2) 所有卡车的所有弧 (launch->recover) 上尝试挂一条无人机子路径 [launch, node, recover]，
         在载重+电量可行的前提下，
    计算目标值，选择“目标值最小”的方案真正执行。
    """
    data = state.data
    if rng is None:
        rng = random.Random()

    for node in removed_nodes:
        # 确保至少有一辆卡车
        trucks = [r for r in state.routes if r.get("type") == "truck"]
        if not trucks:
            hub = data.hub_id or data.depot_id
            tr_new = state.new_vehicle("truck")
            tr_new["path"] = [hub, hub]
            trucks = [tr_new]

        # 以当前解为基线
        base_cost = state.objective()

        best_cost = float("inf")
        best_action = None
        # best_action 结构：
        #   ("truck", truck_route, pos)
        #   ("drone", truck_route, launch_node, recover_node, drone_type)

        # ---------- 1) 先枚举：插回卡车 ----------
        for tr in trucks:
            orig_path = tr["path"][:]      # 固定原始路径
            L = len(orig_path)

            # 插入位置在 [1, L) 之间（末尾 hub 前）
            for pos in range(1, L):
                trial_path = orig_path[:pos] + [node] + orig_path[pos:]
                tr["path"] = trial_path

                cost = state.objective()
                if cost < best_cost:
                    best_cost = cost
                    best_action = ("truck", tr, pos)

                # 回滚
                tr["path"] = orig_path
                state.cached_cost = base_cost

        # ---------- 2) 再枚举：用无人机服务 ----------
        # 该节点总重量（送+取），用于无人机载重 & 能耗估算
        w_total = _node_weight_total(data, node)
        dtype = _drone_type_for(data, w_total)

        if dtype is not None:
            battery = data.drone_battery.get(dtype, float("inf"))

            for tr in trucks:
                path = tr.get("path", [])
                if len(path) < 2:
                    continue

                # 载体无人机数量限制
                if len(tr.get("carried_drones", [])) >= tr.get("max_drones", data.max_drones_per_truck):
                    continue

                # 枚举卡车路径上的相邻弧 (launch -> recover)
                for i in range(len(path) - 1):
                    launch = path[i]
                    recover = path[i + 1]

                    # original 弧长度
                    dist_lr = data.dist_matrix[launch][recover]
                    # 无人机子路程 launch->node->recover 的长度
                    dist_drone = (
                        data.dist_matrix[launch][node]
                        + data.dist_matrix[node][recover]
                    )

                    # 与 pdptw_state 中保持一致的能耗上界估计
                    # energy ≈ 0.5 * w_total + 0.18 * dist_drone
                    energy_est = 0.5 * w_total + 0.18 * dist_drone
                    if energy_est > battery + 1e-9:
                        # 电量不够，换下一个挂点
                        continue

                    # 真正创建一条临时无人机路径并评估
                    dr = state.new_vehicle(
                        "drone",
                        drone_type=dtype,
                        carrier=tr["id"],
                        launch_node=launch,
                        recover_node=recover,
                    )
                    dr["path"] = [launch, node, recover]

                    cost = state.objective()
                    if cost < best_cost:
                        best_cost = cost
                        best_action = ("drone", tr, launch, recover, dtype)

                    # 回滚：删除这条临时无人机
                    state._remove_drone_route(dr)
                    state.cached_cost = base_cost

        # ---------- 3) 执行最佳方案 ----------
        if best_action is None:
            # 兜底：找不到任何比基线好的插入，就新开一辆车
            hub = data.hub_id or data.depot_id
            tr_new = state.new_vehicle("truck")
            tr_new["path"] = [hub, node, hub]
        else:
            kind = best_action[0]
            if kind == "truck":
                _, tr_best, pos_best = best_action
                orig = tr_best["path"]
                tr_best["path"] = orig[:pos_best] + [node] + orig[pos_best:]
            elif kind == "drone":
                _, tr_best, launch, recover, dtype = best_action
                dr = state.new_vehicle(
                    "drone",
                    drone_type=dtype,
                    carrier=tr_best["id"],
                    launch_node=launch,
                    recover_node=recover,
                )
                dr["path"] = [launch, node, recover]

def repair_insert_drone_first(state: PDPTWState,
                              removed_nodes,
                              rng: random.Random | None = None):
    """
    Repair 算子：对 removed_nodes 中的客户，优先尝试用无人机服务；
    若当前所有卡车都挂不上这架无人机（载重/电量/挂架数限制），
    再把该客户留给卡车，用 repair_greedy 插回去。
    """

    data = state.data
    remaining_for_trucks = []

    # 当前已有卡车
    trucks = [r for r in state.routes if r.get("type") == "truck"]

    # 如果现在还没有卡车，就全部交给卡车 repair_greedy，
    # 让 repair_greedy 自己开新车。
    if not trucks:
        remaining_for_trucks.extend(removed_nodes)
        if remaining_for_trucks:
            repair_greedy(state, remaining_for_trucks)
        return

    for node in removed_nodes:
        # 1) 该节点总重量（送+取），用于无人机载荷 & 能耗估算
        w_total = _node_weight_total(data, node)
        dtype = _drone_type_for(data, w_total)

        # 没有任何一种无人机能带得动这个重量 -> 直接给卡车
        if dtype is None:
            remaining_for_trucks.append(node)
            continue

        battery = data.drone_battery.get(dtype, float("inf"))

        best_tr = None
        best_launch = None
        best_recover = None
        best_extra = None

        # 2) 在所有卡车上找“增量距离最小”的挂点 (launch, recover)
        for tr in trucks:
            path = tr.get("path", [])
            if len(path) < 2:
                continue

            # 该车还能挂几架无人机
            if len(tr.get("carried_drones", [])) >= tr.get("max_drones", data.max_drones_per_truck):
                continue

            # 枚举卡车路径上的相邻弧 (l -> r_)
            for i in range(len(path) - 1):
                l = path[i]
                r_ = path[i + 1]

                # 这条无人机子路程 launch->node->recover 的几何长度
                dist_lr = data.dist_matrix[l][r_]
                dist_drone = data.dist_matrix[l][node] + data.dist_matrix[node][r_]
                extra = dist_drone - dist_lr  # 对卡车路径的增量距离

                # 简单估算该无人机飞行的能耗
                # 与 PDPTWState 中一致： energy = 0.5 * peak_payload + 0.18 * total_dist
                # 这里 peak_payload 近似为 w_total，total_dist 为 dist_drone
                energy_est = 0.5 * w_total + 0.18 * dist_drone
                if energy_est > battery + 1e-9:
                    # 电量不够，换下一个挂点
                    continue

                # 增量距离更优则更新
                if (best_extra is None) or (extra < best_extra):
                    best_extra = extra
                    best_tr = tr
                    best_launch = l
                    best_recover = r_

        # 在所有卡车上都找不到合适的挂点 -> 只能交给卡车
        if best_tr is None:
            remaining_for_trucks.append(node)
            continue

        # 3) 真正创建无人机并绑定到 best_tr 上
        dr = state.new_vehicle(
            "drone",
            drone_type=dtype,
            carrier=best_tr["id"],
            launch_node=best_launch,
            recover_node=best_recover,
        )
        dr["path"] = [best_launch, node, best_recover]

    # 4) 剩余无法挂无人机的客户，由卡车 greedy 插回
    if remaining_for_trucks:
        repair_greedy(state, remaining_for_trucks)

def repair_local_greedy(state: PDPTWState,
                        removed_nodes,
                        rng: random.Random):
    """
    局部贪心插入：
      对每个 node：
        - 随机挑一辆 truck；
        - 在该 truck 内部做 best insertion（不会制造重复节点）。
    """
    data = state.data

    for node in removed_nodes:
        trucks = [r for r in state.routes if r.get("type") == "truck"]
        if not trucks:
            # 还没有卡车，先开一辆
            hub = data.hub_id or data.depot_id
            tr_new = state.new_vehicle("truck")
            tr_new["path"] = [hub, hub]
            trucks = [tr_new]

        tr = rng.choice(trucks)
        orig_path = tr["path"][:]          # 固定的“原始路径”
        best_cost = float("inf")
        best_pos = None

        base_cost = state.objective()

        # 插入位置在 [1, len(orig_path)] 之间（末尾 hub 前）
        for pos in range(1, len(orig_path)):
            trial_path = orig_path[:pos] + [node] + orig_path[pos:]
            tr["path"] = trial_path
            cost = state.objective()

            if cost < best_cost:
                best_cost = cost
                best_pos = pos

        # 试验结束，先恢复原路径
        tr["path"] = orig_path
        state.cached_cost = base_cost

        # 真正执行最佳插入
        if best_pos is not None:
            tr["path"] = orig_path[:best_pos] + [node] + orig_path[best_pos:]
        else:
            # 理论不太会走到；兜底另外开一辆车
            hub = data.hub_id or data.depot_id
            tr_new = state.new_vehicle("truck")
            tr_new["path"] = [hub, node, hub]

def repair_regret(state: PDPTWState,
                  removed_nodes,
                  rng: random.Random,
                  k_regret: int = 2):
    """
    后悔插入（Regret-k，默认 k=2）：
      每轮对所有未插入的节点，计算插入到所有卡车的
      多个候选位置 cost 列表，取前 k 个计算 regret，
      选 regret 最大的那个节点真正插入。
    """
    data = state.data
    remaining = list(removed_nodes)

    while remaining:
        trucks = [r for r in state.routes if r.get("type") == "truck"]
        if not trucks:
            # 没有卡车，先开一辆
            hub = data.hub_id or data.depot_id
            tr_new = state.new_vehicle("truck")
            tr_new["path"] = [hub, hub]
            trucks = [tr_new]

        base_cost = state.objective()

        best_info = None  # (regret, node, best_tr, best_pos, best_cost)

        for node in remaining:
            insertion_costs = []   # [(cost, tr, pos), ...]

            for tr in trucks:
                orig_path = tr["path"][:]   # 固定原始路径
                for pos in range(1, len(orig_path)):
                    trial_path = orig_path[:pos] + [node] + orig_path[pos:]
                    tr["path"] = trial_path
                    cost = state.objective()
                    insertion_costs.append((cost, tr, pos))
                    # 回滚
                    tr["path"] = orig_path
                    state.cached_cost = base_cost

            if not insertion_costs:
                continue

            insertion_costs.sort(key=lambda x: x[0])
            best_cost, best_tr, best_pos = insertion_costs[0]
            if len(insertion_costs) >= 2 and k_regret >= 2:
                second_cost = insertion_costs[1][0]
            else:
                second_cost = best_cost
            regret = second_cost - best_cost

            if (best_info is None) or (regret > best_info[0]):
                best_info = (regret, node, best_tr, best_pos, best_cost)

        if best_info is None:
            break

        _, node_star, tr_star, pos_star, _ = best_info
        # 这里一定要基于当前路径重新构造插入，避免历史 trial 残留
        cur_path = tr_star["path"][:]
        tr_star["path"] = cur_path[:pos_star] + [node_star] + cur_path[pos_star:]
        remaining.remove(node_star)

def repair_insert_drone_multi(state: PDPTWState,
                              removed_nodes: list[int],
                              rng: random.Random | None = None,
                              max_stops_per_drone: int = 4,
                              energy_limit: float = 1.0):
    """
    多点无人机 Repair：
    - 尝试把 removed_nodes 打包成若干架无人机 sortie，每架最多 max_stops_per_drone 个客户点
    - 能耗按 _drone_path_energy_and_peak；约束：energy <= energy_limit 且 peak_payload <= payload_capacity[dtype]
    - 若无法无人机承载，则回退给卡车 greedy
    """

    if rng is None:
        rng = random.Random(0)

    data = state.data
    trucks = [r for r in state.routes if r.get("type") == "truck"]
    if not trucks:
        return repair_greedy(state, removed_nodes, rng)

    remaining = removed_nodes[:]
    rng.shuffle(remaining)

    remaining_for_trucks: list[int] = []

    while remaining:
        # 选一个种子客户点
        seed = remaining.pop(0)

        best_plan = None
        # best_plan = (best_tr, launch, recover, dtype, seq, extra_cost)

        # 对每辆卡车，枚举 launch/recover（先给你一个“跨段允许”的版本）
        for tr in trucks:
            path = tr.get("path", [])
            if len(path) < 2:
                continue

            # 枚举 i<j 的挂点（跨段）
            for i in range(len(path) - 1):
                for j in range(i + 1, len(path)):
                    launch = path[i]
                    recover = path[j]

                    # 先用 seed 开始序列
                    seq = [seed]
                    # 在剩余里挑点追加（最多 max_stops_per_drone）
                    pool = remaining[:]  # 候选

                    # 迭代追加
                    while len(seq) < max_stops_per_drone and pool:
                        # 选择一个“增量距离最小”的点追加到末尾（也可以做最便宜插入，这里先用追加版）
                        last = seq[-1]
                        best_next = None
                        best_delta = None

                        for cand in pool:
                            # 追加 cand 的增量：last->cand->recover 替换 last->recover
                            delta = data.dist_matrix[last][cand] + data.dist_matrix[cand][recover] - data.dist_matrix[last][recover]
                            if best_delta is None or delta < best_delta:
                                best_delta = delta
                                best_next = cand

                        # 试着追加 best_next，看约束是否仍可行
                        trial_seq = seq + [best_next]
                        trial_path = [launch] + trial_seq + [recover]

                        # 机型选择：按 peak_payload 选能承载的最小机型（或你自己的策略）
                        # 先粗估 peak 需要：用严格核算来选 dtype
                        feasible_any = False
                        chosen_dtype = None
                        best_energy = None

                        for dtype, cap in data.drone_payload_capacity.items():
                            total_dist, energy, peak_payload = _drone_path_energy_and_peak(data, trial_path, dtype)
                            if peak_payload <= cap + 1e-9 and energy <= energy_limit + 1e-9:
                                feasible_any = True
                                # 选 energy 更小的（或选 cap 最小的也行）
                                if best_energy is None or energy < best_energy:
                                    best_energy = energy
                                    chosen_dtype = dtype

                        if not feasible_any:
                            break  # 不能再加了

                        # 能加：接受这次追加，并从 pool/remaining 移除
                        seq = trial_seq
                        pool.remove(best_next)

                    # seq 已经尽量扩展完，评估这条 sortie 的“额外距离”
                    # extra = (launch->first + ... + last->recover) - (launch->recover)
                    sortie_path = [launch] + seq + [recover]

                    # 再最终选一次 dtype（防止上面最后一次 break 没更新）
                    best_dtype = None
                    best_energy = None
                    best_peak = None
                    total_dist = None

                    for dtype, cap in data.drone_payload_capacity.items():
                        td, en, pk = _drone_path_energy_and_peak(data, sortie_path, dtype)
                        if pk <= cap + 1e-9 and en <= energy_limit + 1e-9:
                            if best_energy is None or en < best_energy:
                                best_dtype, best_energy, best_peak, total_dist = dtype, en, pk, td

                    if best_dtype is None:
                        continue

                    extra = total_dist - data.dist_matrix[launch][recover]

                    # 你也可以把 state.objective() 的增量算进去，但会慢很多；
                    # 这里先用 extra 作为 proxy，让算子先把多点无人机“造出来”
                    if best_plan is None or extra < best_plan[-1]:
                        best_plan = (tr, launch, recover, best_dtype, seq, extra)

        if best_plan is None:
            # seed 无法被无人机服务，交给卡车
            remaining_for_trucks.append(seed)
            continue

        best_tr, launch, recover, dtype, seq, _ = best_plan

        # 把 seq 中其余点从 remaining 删除（seed 已经 pop 掉了）
        for n in seq:
            if n != seed and n in remaining:
                remaining.remove(n)

        dr = state.new_vehicle(
            "drone",
            drone_type=dtype,
            carrier=best_tr["id"],
            launch_node=launch,
            recover_node=recover,
        )
        dr["path"] = [launch] + seq + [recover]

    # 剩余的交给卡车
    if remaining_for_trucks:
        repair_greedy(state, remaining_for_trucks, rng)

    return state

# ============================================================
#  Acceptance（SA 模拟退火）
# ============================================================
def accept_or_not(cur_cost: float,
                  new_cost: float,
                  temp: float,
                  rng: random.Random) -> bool:
    """
    模拟退火接受准则：
    - 若新解更好，必然接受；
    - 若新解更差，以 exp((cur-new)/T) 的概率接受。
    """
    if new_cost < cur_cost:
        return True
    else:
        # 差值为 0 时也有 >0 的接受概率，这样解可以“游走”
        delta = cur_cost - new_cost
        prob = math.exp(delta / temp) if temp > 1e-9 else 0.0
        return rng.random() < prob
