# alns_operators.py
# -*- coding: utf-8 -*-
"""
ALNS 算子模块（改进版）：
- 约束口径（仅在算子层面强制，不改 state）：
  1) floor=1 客户点：只能由无人机服务（repair 时禁止插回卡车）
  2) 无人机可一次服务多个客户（支持把节点插入到已有无人机路径；支持新建多点无人机路径）
  3) 无人机能耗估算公式改为：energy += (0.217*payload + 0.185) * seg_dist_km
"""

import math
import random
from copy import deepcopy
from typing import List, Tuple, Optional

from pdptw_state import PDPTWState

METER_TO_KM = 1.0 / 1000.0


# ===========================
# 小工具
# ===========================
def _is_customer_node(data, node: int) -> bool:
    if node is None:
        return False
    return bool(data.find_order_by_delivery_node(node) or data.find_order_by_pickup_node(node))


def _node_floor(data, node: int) -> int:
    if node is None:
        return 0
    did = data.find_order_by_delivery_node(node)
    if did:
        return int(data.orders["delivery"][did].get("floor", 0))
    pid = data.find_order_by_pickup_node(node)
    if pid:
        return int(data.orders["pickup"][pid].get("floor", 0))
    return 0


def _to_km(dist: float) -> float:
    """兼容：dist_matrix 有时是米，有时是 km；用阈值粗判。"""
    d = float(dist)
    return d * METER_TO_KM if d > 200.0 else d


def _node_delivery_weight(data, node: int) -> float:
    did = data.find_order_by_delivery_node(node)
    if did:
        return float(data.orders["delivery"][did]["weight"])
    return 0.0


def _node_pickup_weight(data, node: int) -> float:
    pid = data.find_order_by_pickup_node(node)
    if pid:
        return float(data.orders["pickup"][pid]["weight"])
    return 0.0


def _drone_type_for(data, peak_payload: float):
    """选择能承载 peak_payload 的无人机类型（第一个 cap>=payload）。"""
    for dtype, cap in data.drone_payload_capacity.items():
        if peak_payload <= cap + 1e-9:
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
            if _is_customer_node(data, n):
                triples.append((tr, idx, n))
    return triples


def _collect_trucks(state: PDPTWState):
    return [r for r in state.routes if r.get("type") == "truck"]


def _collect_drones(state: PDPTWState):
    return [r for r in state.routes if r.get("type") == "drone"]


# ===========================
# 无人机能耗 / 可行性估算（算子内用）
# ===========================
def _estimate_drone_energy_and_peak_payload(data, dtype: str, path: List[int]) -> Tuple[float, float]:
    """
    按你指定的近似模型计算能耗：
      energy += (0.217 * payload + 0.185) * seg_dist_km
    payload 为动态载荷：
      初始 payload = 路径中所有 delivery 的重量总和
      到达 node 后：delivery 减，pickup 加（先送后取）
    返回：(energy, peak_payload)
    """
    if not path or len(path) < 2:
        return 0.0, 0.0

    # 初始载荷：所有 delivery
    cur_payload = 0.0
    for n in path[1:-1]:
        cur_payload += _node_delivery_weight(data, n)
    peak_payload = cur_payload

    energy = 0.0
    for i in range(1, len(path)):
        prev = path[i - 1]
        node = path[i]
        seg_dist_raw = float(data.dist_matrix[prev][node])
        seg_dist_km = _to_km(seg_dist_raw)

        energy += (0.217 * cur_payload + 0.185) * seg_dist_km

        # 到达 node：先送后取，更新载荷
        w_del = _node_delivery_weight(data, node)
        if w_del > 0:
            cur_payload = max(cur_payload - w_del, 0.0)

        w_pick = _node_pickup_weight(data, node)
        if w_pick > 0:
            cur_payload += w_pick

        peak_payload = max(peak_payload, cur_payload)

    return energy, peak_payload


def _drone_path_feasible(data, truck_route, dtype: str, dpath: List[int]) -> bool:
    """
    算子级可行性：
    - 载体挂架数限制
    - 电池续航
    - 峰值载荷 <= capacity
    - launch/recover 必须在 carrier truck path 上（与 state 的检查保持一致方向）
    """
    if len(dpath) < 3:
        return False

    battery = float(data.drone_battery.get(dtype, 0.0))
    cap = float(data.drone_payload_capacity.get(dtype, 0.0))

    energy, peak_payload = _estimate_drone_energy_and_peak_payload(data, dtype, dpath)
    if energy > battery + 1e-9:
        return False
    if peak_payload > cap + 1e-9:
        return False

    launch = dpath[0]
    recover = dpath[-1]
    tpath = truck_route.get("path", [])
    if (launch not in tpath) or (recover not in tpath):
        return False

    # 挂架数限制（创建新无人机时用；插入已有无人机不用再加）
    return True


def _ensure_at_least_one_truck(state: PDPTWState):
    data = state.data
    trucks = _collect_trucks(state)
    if trucks:
        return trucks
    hub = data.hub_id or data.depot_id
    tr_new = state.new_vehicle("truck")
    tr_new["path"] = [hub, hub]
    return [tr_new]


# ============================================================
#  Destroy Operators
# ============================================================
def destroy_random_customers(state: PDPTWState,
                             rng: random.Random,
                             remove_ratio: float = 0.1) -> List[int]:
    """
    随机删除客户节点：
    - 只从 truck 路径中删客户节点（不直接动无人机）
    - 但为了配合 floor=1 只能无人机：这里允许删 floor=1 也可以（repair 会强制用无人机修复）
    """
    data = state.data
    truck_routes = [r for r in state.routes if r.get("type") == "truck"]
    all_customer_nodes = []
    for tr in truck_routes:
        for n in tr.get("path", [])[1:-1]:
            if _is_customer_node(data, n):
                all_customer_nodes.append((tr, n))

    if not all_customer_nodes:
        return []

    unique_nodes = list({n for _, n in all_customer_nodes})
    k = max(1, int(len(unique_nodes) * remove_ratio))
    k = min(k, len(unique_nodes))
    removed_nodes = rng.sample(unique_nodes, k)

    for tr in truck_routes:
        old_path = tr["path"]
        new_path = []
        for idx, n in enumerate(old_path):
            if idx == 0 or idx == len(old_path) - 1:
                new_path.append(n)
            else:
                if n not in removed_nodes:
                    new_path.append(n)
        if len(new_path) < 2:
            hub = data.hub_id or data.depot_id
            new_path = [hub, hub]
        tr["path"] = new_path

    return removed_nodes


def destroy_greedy_customers(state: PDPTWState,
                             rng: random.Random,
                             remove_ratio: float = 0.1) -> List[int]:
    """
    贪心删除：试删候选节点，选最优。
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
        candidates = [n for n in unique_nodes if n not in removed_nodes]
        if not candidates:
            break

        best_node = None
        best_cost = float("inf")

        for node in candidates:
            tmp_state = deepcopy(state)
            for tr in tmp_state.routes:
                path = tr.get("path", [])
                if node in path:
                    tr["path"] = [x for x in path if x != node]
                    if len(tr["path"]) < 2:
                        hub = data.hub_id or data.depot_id
                        tr["path"] = [hub, hub]

            cost = tmp_state.objective()
            if cost < best_cost:
                best_cost = cost
                best_node = node

        if best_node is None:
            break

        for tr in state.routes:
            path = tr.get("path", [])
            if best_node in path:
                tr["path"] = [x for x in path if x != best_node]
                if len(tr["path"]) < 2:
                    hub = data.hub_id or data.depot_id
                    tr["path"] = [hub, hub]

        removed_nodes.append(best_node)

    return removed_nodes


def destroy_related_customers(state: PDPTWState,
                              rng: random.Random,
                              remove_ratio: float = 0.1) -> List[int]:
    """
    相关性删除：围绕 seed 按距离近删。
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
    sorted_nodes = sorted(unique_nodes, key=lambda n: data.dist_matrix[seed][n])
    removed_nodes = sorted_nodes[:k]

    for tr in state.routes:
        if tr.get("type") != "truck":
            continue
        path = tr.get("path", [])
        new_path = []
        for idx, n in enumerate(path):
            if (idx not in (0, len(path) - 1)) and (n in removed_nodes) and _is_customer_node(data, n):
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
    级联随机删除：依赖 state.cascade_remove_from_truck（你已有）。
    """
    triples = _collect_truck_customers(state)
    if not triples:
        return []

    unique_nodes = sorted({n for (_, _, n) in triples})
    k = max(1, int(len(unique_nodes) * remove_ratio))
    k = min(k, len(unique_nodes))

    removed_customers = set()
    seeds = rng.sample(triples, k)

    for tr, _, node in seeds:
        truck_id = tr["id"]
        path = tr["path"]
        if node not in path:
            continue
        cur_idx = path.index(node)
        info = state.cascade_remove_from_truck(truck_id, cur_idx)
        for c in info["removed_customers"]:
            removed_customers.add(c)

    return sorted(removed_customers)


# ============================================================
#  Repair Operators
# ============================================================
def _try_insert_into_truck_positions(state: PDPTWState, node: int) -> Optional[Tuple[float, tuple]]:
    """
    尝试把 node 插回任意卡车任意位置，返回 (best_cost, action)
    action = ("truck", tr, pos)
    但：floor=1 禁止插回卡车（算子层强制）。
    """
    data = state.data
    if _node_floor(data, node) == 1:
        return None

    trucks = _ensure_at_least_one_truck(state)
    base_cost = state.objective()

    best_cost = float("inf")
    best_action = None

    for tr in trucks:
        orig = tr["path"][:]
        for pos in range(1, len(orig)):
            tr["path"] = orig[:pos] + [node] + orig[pos:]
            cost = state.objective()
            if cost < best_cost:
                best_cost = cost
                best_action = ("truck", tr, pos)
            tr["path"] = orig
            state.cached_cost = base_cost

    if best_action is None:
        return None
    return best_cost, best_action


def _try_insert_into_existing_drones(state: PDPTWState, node: int) -> Optional[Tuple[float, tuple]]:
    """
    把 node 插入到“已有无人机路径”内部（实现多货物/多客户无人机）。
    action = ("drone_insert", drone_route, insert_pos)
    insert_pos: 在 drone_route["path"] 中插入的位置（1..len-1 之间）
    """
    data = state.data
    drones = _collect_drones(state)
    if not drones:
        return None

    base_cost = state.objective()
    best_cost = float("inf")
    best_action = None

    for dr in drones:
        dpath = dr.get("path", [])
        if len(dpath) < 3:
            continue
        carrier = dr.get("carrier")
        if carrier is None:
            continue

        # 找载体卡车对象
        truck = None
        for tr in state.routes:
            if tr.get("type") == "truck" and tr.get("id") == carrier:
                truck = tr
                break
        if truck is None:
            continue

        dtype = dr.get("drone_type", "default")
        battery = float(data.drone_battery.get(dtype, 0.0))
        cap = float(data.drone_payload_capacity.get(dtype, 0.0))

        orig_path = dpath[:]
        # 插入到无人机内部（不动首尾 anchor）
        for pos in range(1, len(orig_path)):
            trial = orig_path[:pos] + [node] + orig_path[pos:]
            # 算子层检查：能耗/载荷/锚点仍在 truck path
            energy, peak = _estimate_drone_energy_and_peak_payload(data, dtype, trial)
            if energy > battery + 1e-9 or peak > cap + 1e-9:
                continue
            if (trial[0] not in truck["path"]) or (trial[-1] not in truck["path"]):
                continue

            dr["path"] = trial
            cost = state.objective()
            if cost < best_cost:
                best_cost = cost
                best_action = ("drone_insert", dr, pos)

            dr["path"] = orig_path
            state.cached_cost = base_cost

    if best_action is None:
        return None
    return best_cost, best_action


def _build_multi_node_drone_path_nn(data, launch: int, recover: int, nodes: List[int]) -> List[int]:
    """
    简单最近邻排序：launch -> ...nodes... -> recover
    """
    if not nodes:
        return [launch, recover]
    un = nodes[:]
    cur = launch
    seq = []
    while un:
        nxt = min(un, key=lambda x: float(data.dist_matrix[cur][x]))
        seq.append(nxt)
        un.remove(nxt)
        cur = nxt
    return [launch] + seq + [recover]


def _try_create_new_drone_multi(state: PDPTWState, node: int, pool: List[int], max_bundle: int = 3) -> Optional[Tuple[float, tuple]]:
    """
    新建一条无人机路径，一次服务多个节点（从 pool 里取若干个与 node 近的）
    action = ("drone_new_multi", truck, launch, recover, dtype, dpath_nodes)
    """
    data = state.data
    trucks = _ensure_at_least_one_truck(state)
    base_cost = state.objective()

    # 候选节点：优先把 floor=1 的聚在一起（这最符合你的业务约束）
    cand = [n for n in pool if n != node]
    # 选最近的若干个
    cand.sort(key=lambda x: float(data.dist_matrix[node][x]))
    bundle_nodes_list = []
    # 至少包含 node 自身
    bundle_nodes_list.append([node])
    # 再尝试 node + 1个、node + 2个 ...（最多 max_bundle）
    for k in range(1, max_bundle):
        if len(cand) >= k:
            bundle_nodes_list.append([node] + cand[:k])

    best_cost = float("inf")
    best_action = None

    for tr in trucks:
        # 挂架数限制：新建无人机要检查
        if len(tr.get("carried_drones", [])) >= tr.get("max_drones", data.max_drones_per_truck):
            continue

        tpath = tr.get("path", [])
        if len(tpath) < 2:
            continue

        # 枚举相邻弧作为 (launch, recover)
        for i in range(len(tpath) - 1):
            launch = tpath[i]
            recover = tpath[i + 1]

            for bundle_nodes in bundle_nodes_list:
                # 先用 NN 排序形成无人机访问序
                dpath = _build_multi_node_drone_path_nn(data, launch, recover, bundle_nodes)

                # 估算峰载荷选型
                # peak_payload 用我们能耗函数返回的 peak，更靠谱
                # 但先粗选型：给个偏保守的上界也行，这里直接用计算值
                # 先试一个 dtype：用 peak 选
                energy_tmp, peak_tmp = _estimate_drone_energy_and_peak_payload(data, "default", dpath)
                dtype = _drone_type_for(data, peak_tmp)
                if dtype is None:
                    continue

                # 用 dtype 重新算能耗/峰载
                battery = float(data.drone_battery.get(dtype, 0.0))
                cap = float(data.drone_payload_capacity.get(dtype, 0.0))
                energy, peak = _estimate_drone_energy_and_peak_payload(data, dtype, dpath)
                if energy > battery + 1e-9 or peak > cap + 1e-9:
                    continue

                # 创建临时无人机评估
                dr = state.new_vehicle(
                    "drone",
                    drone_type=dtype,
                    carrier=tr["id"],
                    launch_node=launch,
                    recover_node=recover,
                )
                dr["path"] = dpath

                cost = state.objective()
                if cost < best_cost:
                    best_cost = cost
                    best_action = ("drone_new_multi", tr, launch, recover, dtype, bundle_nodes)

                # 回滚：删除这条临时无人机
                state._remove_drone_route(dr)
                state.cached_cost = base_cost

    if best_action is None:
        return None
    return best_cost, best_action


def repair_greedy(state: PDPTWState, removed_nodes, rng: random.Random | None = None):
    """
    贪心修复（增强版）：
    对每个 node：
      - 若 floor=1：只允许无人机（插入已有无人机 or 新建多点无人机）
      - 否则：卡车插入 / 插入已有无人机 / 新建多点无人机 三者择优
    同时：新建无人机时允许“一次服务多个 removed nodes”（bundle）。
    """
    data = state.data
    if rng is None:
        rng = random.Random()

    # 为了更容易形成“多点无人机”，先把 floor=1 的优先修复
    removed = list(removed_nodes)
    removed.sort(key=lambda n: 0 if _node_floor(data, n) == 1 else 1)

    # 用集合维护“尚未处理”的池，供 bundle 使用
    pool = set(removed)

    while pool:
        # 取一个待修复节点
        node = next(iter(pool))
        pool.remove(node)

        base_cost = state.objective()
        best_cost = float("inf")
        best_action = None

        # 1) 尝试插入已有无人机（多点无人机）
        ret = _try_insert_into_existing_drones(state, node)
        if ret is not None:
            c, act = ret
            if c < best_cost:
                best_cost, best_action = c, act

        # 2) 尝试新建多点无人机：把 node 和附近若干个（优先 floor=1）打包
        # bundle pool：优先 floor=1，其次其它
        pool_list = list(pool)
        # 给个偏好：floor=1 优先被一起打包
        pool_list.sort(key=lambda x: (0 if _node_floor(data, x) == 1 else 1, float(data.dist_matrix[node][x])))

        ret2 = _try_create_new_drone_multi(state, node, pool_list, max_bundle=3)
        if ret2 is not None:
            c, act = ret2
            if c < best_cost:
                best_cost, best_action = c, act

        # 3) 尝试插回卡车（但 floor=1 禁止）
        ret3 = _try_insert_into_truck_positions(state, node)
        if ret3 is not None:
            c, act = ret3
            if c < best_cost:
                best_cost, best_action = c, act

        # 4) 执行 best_action
        if best_action is None:
            # 兜底：如果 floor=1，强制给一个无人机（最简单挂一段弧）
            # 如果不是 floor=1，就开新车
            if _node_floor(data, node) == 1:
                trucks = _ensure_at_least_one_truck(state)
                tr = trucks[0]
                tpath = tr["path"]
                if len(tpath) < 2:
                    hub = data.hub_id or data.depot_id
                    tr["path"] = [hub, hub]
                    tpath = tr["path"]
                launch, recover = tpath[0], tpath[1] if len(tpath) > 1 else tpath[0]
                dpath = [launch, node, recover]

                # 选型（用 peak 选）
                energy0, peak0 = _estimate_drone_energy_and_peak_payload(data, "default", dpath)
                dtype = _drone_type_for(data, peak0) or "default"

                dr = state.new_vehicle("drone", drone_type=dtype, carrier=tr["id"],
                                       launch_node=launch, recover_node=recover)
                dr["path"] = dpath
            else:
                hub = data.hub_id or data.depot_id
                tr_new = state.new_vehicle("truck")
                tr_new["path"] = [hub, node, hub]
        else:
            kind = best_action[0]

            if kind == "truck":
                _, tr_best, pos_best = best_action
                orig = tr_best["path"]
                tr_best["path"] = orig[:pos_best] + [node] + orig[pos_best:]

            elif kind == "drone_insert":
                _, dr, pos = best_action
                orig = dr["path"]
                dr["path"] = orig[:pos] + [node] + orig[pos:]

            elif kind == "drone_new_multi":
                _, tr_best, launch, recover, dtype, bundle_nodes = best_action
                # 真正创建一条无人机路径（多点）
                dpath = _build_multi_node_drone_path_nn(data, launch, recover, bundle_nodes)
                dr = state.new_vehicle(
                    "drone",
                    drone_type=dtype,
                    carrier=tr_best["id"],
                    launch_node=launch,
                    recover_node=recover,
                )
                dr["path"] = dpath

                # 把 bundle 中其余节点从 pool 里移除（已经一起服务）
                for bn in bundle_nodes:
                    if bn in pool:
                        pool.remove(bn)

        state.cached_cost = base_cost  # 防止缓存污染（下一轮会重新 objective）


def repair_insert_drone_first(state: PDPTWState, removed_nodes, rng: random.Random | None = None):
    """
    无人机优先修复（增强版）：
    - floor=1：必须无人机（可插入已有无人机 / 可新建多点无人机）
    - floor=0：优先无人机，不行再交给 repair_greedy（repair_greedy 会允许卡车）
    """
    data = state.data
    if rng is None:
        rng = random.Random()

    floor1 = [n for n in removed_nodes if _node_floor(data, n) == 1]
    floor0 = [n for n in removed_nodes if _node_floor(data, n) != 1]

    # floor=1 必须处理完（强制无人机）
    if floor1:
        repair_greedy(state, floor1, rng=rng)

    # floor=0：仍然走增强版 greedy（里面会比较 truck vs drone）
    if floor0:
        repair_greedy(state, floor0, rng=rng)


def repair_local_greedy(state: PDPTWState, removed_nodes, rng: random.Random):
    """
    局部贪心（保持简单，但加 floor=1 禁止卡车插入）：
    - floor=1：转交 repair_greedy（强制无人机 + 多点能力）
    - floor=0：随机选车做 best insertion
    """
    data = state.data
    floor1 = [n for n in removed_nodes if _node_floor(data, n) == 1]
    floor0 = [n for n in removed_nodes if _node_floor(data, n) != 1]

    if floor1:
        repair_greedy(state, floor1, rng=rng)

    for node in floor0:
        trucks = _ensure_at_least_one_truck(state)
        tr = rng.choice(trucks)
        orig_path = tr["path"][:]
        base_cost = state.objective()

        best_cost = float("inf")
        best_pos = None

        for pos in range(1, len(orig_path)):
            tr["path"] = orig_path[:pos] + [node] + orig_path[pos:]
            cost = state.objective()
            if cost < best_cost:
                best_cost = cost
                best_pos = pos

        tr["path"] = orig_path
        state.cached_cost = base_cost

        if best_pos is not None:
            tr["path"] = orig_path[:best_pos] + [node] + orig_path[best_pos:]
        else:
            hub = data.hub_id or data.depot_id
            tr_new = state.new_vehicle("truck")
            tr_new["path"] = [hub, node, hub]


def repair_regret(state: PDPTWState, removed_nodes, rng: random.Random, k_regret: int = 2):
    """
    后悔插入（简化增强）：
    - floor=1：直接交给 repair_greedy（强制无人机）
    - floor=0：按原 regret 思路插回卡车（不考虑无人机 regret，避免复杂度暴涨）
    """
    data = state.data
    floor1 = [n for n in removed_nodes if _node_floor(data, n) == 1]
    floor0 = [n for n in removed_nodes if _node_floor(data, n) != 1]

    if floor1:
        repair_greedy(state, floor1, rng=rng)

    remaining = list(floor0)

    while remaining:
        trucks = _ensure_at_least_one_truck(state)
        base_cost = state.objective()

        best_info = None  # (regret, node, best_tr, best_pos, best_cost)

        for node in remaining:
            insertion_costs = []

            for tr in trucks:
                orig_path = tr["path"][:]
                for pos in range(1, len(orig_path)):
                    tr["path"] = orig_path[:pos] + [node] + orig_path[pos:]
                    cost = state.objective()
                    insertion_costs.append((cost, tr, pos))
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
        cur_path = tr_star["path"][:]
        tr_star["path"] = cur_path[:pos_star] + [node_star] + cur_path[pos_star:]
        remaining.remove(node_star)


# ============================================================
#  Acceptance（SA 模拟退火）
# ============================================================
def accept_or_not(cur_cost: float, new_cost: float, temp: float, rng: random.Random) -> bool:
    if new_cost < cur_cost:
        return True
    delta = cur_cost - new_cost
    prob = math.exp(delta / temp) if temp > 1e-9 else 0.0
    return rng.random() < prob
