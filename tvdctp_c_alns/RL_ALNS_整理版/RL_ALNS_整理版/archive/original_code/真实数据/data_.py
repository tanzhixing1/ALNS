import json
import random
import math
import os
from typing import Tuple, List, Dict
from shenzhen_osm_matrix import build_shenzhen_drive_graph, compute_road_distance_matrix
import numpy as np

def align_time_windows_for_same_node(orders, mode="delivery_to_pickup"):
    """
    orders: data["orders"]，含 {"delivery": {...}, "pickup": {...}}
    mode:
      - "delivery_to_pickup": pickup 的 time_window 复制 delivery
      - "intersection": 取交集（更严格）
      - "union": 取并集（更宽松）
    """
    delivery = orders.get("delivery", {})
    pickup = orders.get("pickup", {})

    # 1) 建 node -> delivery_order（若一个节点有多个delivery，你可以改成 list，这里先用第一个）
    del_map = {}
    for oid, o in delivery.items():
        n = int(o["destination"])
        if n not in del_map:
            del_map[n] = o

    # 2) 对每个 pickup，如果该节点也有 delivery，就对齐 time_window
    for pid, p in pickup.items():
        n = int(p["origin"])
        if n not in del_map:
            continue
        d = del_map[n]

        tw_d = d["time_window"]
        tw_p = p["time_window"]

        if mode == "delivery_to_pickup":
            p["time_window"] = [tw_d[0], tw_d[1]]
        elif mode == "intersection":
            p["time_window"] = [max(tw_d[0], tw_p[0]), min(tw_d[1], tw_p[1])]
        elif mode == "union":
            p["time_window"] = [min(tw_d[0], tw_p[0]), max(tw_d[1], tw_p[1])]
        else:
            raise ValueError("unknown mode")

def _weighted_choice(rng: random.Random, items_with_w: List[Tuple[str, float]]) -> str:
    """按权重随机选择，返回 key。"""
    total = sum(w for _, w in items_with_w)
    if total <= 0:
        # 退化：均匀随机
        return rng.choice([k for k, _ in items_with_w])
    x = rng.random() * total
    acc = 0.0
    for k, w in items_with_w:
        acc += w
        if x <= acc:
            return k
    return items_with_w[-1][0]

def generate_pdptw_drones_instance(
    num_ports=1,
    num_hubs=2,
    num_depots=1,
    num_customers=8,
    num_containers=3,
    seed=42,
    map_size=300,
    output_file="pdptw_drones_instance.json",
    # === 灵敏度分析参数：Pick : Delivery : Both ===
    mix_ratio: Tuple[float, float, float] = (1.0, 1.0, 1.0),
    # floor=1 占比
    floor1_ratio: float = 0.5,
    # 是否允许 container origin 从 hubs 选
    container_origin_allow_hub: bool = False,
    # 订单重量范围
    order_weight_range: Tuple[float, float] = (0.0, 30.0),
    use_shenzhen_map: bool = True,
    shenzhen_bbox=(113.75, 114.62, 22.45, 22.90),  # (min_lon,max_lon,min_lat,max_lat)
):
    rng = random.Random(seed)

    # =========================
    # 0) 小工具
    # =========================
    def rand_xy(x_range, y_range):
        return [rng.randint(*x_range), rng.randint(*y_range)]

    def rand_lonlat_in_bbox(lon_min, lon_max, lat_min, lat_max):
        return [rng.uniform(lon_min, lon_max), rng.uniform(lat_min, lat_max)]

    def sample_within_radius_km(center_lonlat, r_km=5.0):
        """在经纬度平面上做近似采样：港口周围 r_km 半径内取点（足够用于生成仓库点）。"""
        lon0, lat0 = center_lonlat
        theta = rng.random() * 2 * math.pi
        rad = r_km * math.sqrt(rng.random())  # 面积均匀
        dlat = (rad * math.sin(theta)) / 111.0
        dlon = (rad * math.cos(theta)) / (111.0 * math.cos(math.radians(lat0)) + 1e-9)
        return [lon0 + dlon, lat0 + dlat]

    # =========================
    # 1) 坐标生成/固定（这一段只负责生成 depots/ports/hubs/customers）
    # =========================
    if use_shenzhen_map:
        # --- 固定盐田港集装箱码头（真实坐标）---
        # 你提供的是 (lat, lon)，此处统一成 [lon, lat]
        yantian_port = [114.273432, 22.575995]  # [lon, lat]
        # --- 罗湖区 bbox（你也可以自己微调范围）---
        # 这里按你之前的逻辑：114°06′-114°22′, 22°53′-22°62′
        luohu_lon_min, luohu_lon_max = 114 + 6 / 60, 114 + 22 / 60
        luohu_lat_min, luohu_lat_max = 22 + 53 / 60, 22 + 62 / 60

        # depots / trailer_depots：港口周围 5km
        depots = {100 + i: sample_within_radius_km(yantian_port, r_km=5.0) for i in range(num_depots)}
        trailer_depots = {300 + i: sample_within_radius_km(yantian_port, r_km=5.0) for i in range(num_depots)}

        # ports：固定 1 个盐田港；如果 num_ports>1，其它港口也在港口附近 5km 内生成
        ports = {500: yantian_port}
        for i in range(1, num_ports):
            ports[500 + i] = sample_within_radius_km(yantian_port, r_km=5.0)        # hubs：固定你给的 3 个中转仓库（真实坐标）
        # 你提供的是 (lat, lon)，此处统一成 [lon, lat]
        hubs = {}
        hub_fixed_list = [
            (700, [114.036266, 22.715809]),  # 京东观澜配送中心
            (701, [113.828478, 22.616661]),  # 顺丰华南转运中心
            (702, [114.103008, 22.636102]),  # 圆通速递深圳转运中心
        ]

        # 若 num_hubs <= 3：取前 num_hubs 个真实中转仓
        for idx, (hid, lonlat) in enumerate(hub_fixed_list):
            if idx >= num_hubs:
                break
            hubs[hid] = lonlat

        # 若 num_hubs > 3：多出来的 hub 仍在罗湖区 bbox 内随机生成
        for i in range(len(hubs), num_hubs):
            hubs[700 + i] = rand_lonlat_in_bbox(luohu_lon_min, luohu_lon_max, luohu_lat_min, luohu_lat_max)


        # customers：全部在罗湖区内
        customers = {
            900 + i: rand_lonlat_in_bbox(luohu_lon_min, luohu_lon_max, luohu_lat_min, luohu_lat_max)
            for i in range(num_customers)
        }

    else:
        # 车头仓库（tractor 起点）
        depots = {i + 100: rand_xy((0, 20), (0, 20)) for i in range(num_depots)}
        # 斗仓库（trailer 起点）
        trailer_depots = {i + 300: rand_xy((0, 20), (0, 20)) for i in range(num_depots)}
        # 港口
        ports = {i + 500: rand_xy((0, 40), (0, 40)) for i in range(num_ports)}
        # hub
        hubs = {i + 700: rand_xy((10, 50), (10, 50)) for i in range(num_hubs)}
        # customers
        customers = {i + 900: rand_xy((180, map_size), (180, map_size)) for i in range(num_customers)}

    # =========================
    # 2) 组装 data 基础结构（nodes / parameters）
    # =========================
    data = {
        "depot_id": list(depots.keys()),
        "trailer_depot_id": list(trailer_depots.keys()),
        "ports_id": list(ports.keys()),
        "hub_id": list(hubs.keys()),
        "customers_id": list(customers.keys()),
        "nodes": {},

        "parameters": {
            "Tractor": {   # 映射 doc: truck
                "unit_transportation_cost": 1.93,
                "fixed fee": 166,
                "speed": 30,  # km/h -> 后面转 km/min
                "maximum_driving_distance": 100000
            },
            "Trailer": {
                "fixed fee": 0,
                "maximum_driving_distance": 100000
            },
            "Truck": {     # 映射 doc: van
                "unit_transportation_cost": 0.875,
                "fixed fee": 59,
                "speed": 40,  # km/h -> 后面转 km/min
                "load_capacity": 500,
                "maximum_driving_distance": 10000
            },
            "Drone": {
                "unit_transportation_cost": 0.052,
                "fixed fee": 169,
                "speed": 80,  # km/h -> 后面转 km/min
                "load_capacity": 90,
                "maximum_driving_distance": 10000,
                "battery_capacity": 13.8
            }
        },

        "containers": {},
        "orders": {"delivery": {}, "pickup": {}}
    }

    # nodes
    all_nodes = {}
    all_nodes.update(depots)
    all_nodes.update(trailer_depots)
    all_nodes.update(ports)
    all_nodes.update(hubs)
    all_nodes.update(customers)
    data["nodes"] = {int(k): v for k, v in all_nodes.items()}

    # =========================
    # 3) 构建深圳路网距离矩阵（必须在 nodes 完整之后）
    # =========================
    if use_shenzhen_map:
        node_id_order = sorted(data["nodes"].keys())
        nodes_lonlat = {
            nid: (float(data["nodes"][nid][0]), float(data["nodes"][nid][1]))
            for nid in node_id_order
        }

        G = build_shenzhen_drive_graph()
        D = compute_road_distance_matrix(G, node_id_order, nodes_lonlat)  # 你的实现：km
        D = np.array(D, dtype=float)

        # Haversine 兜底（km）
        def haversine_km(lon1, lat1, lon2, lat2):
            R = 6371.0
            phi1, phi2 = np.radians(lat1), np.radians(lat2)
            dphi = phi2 - phi1
            dlmb = np.radians(lon2 - lon1)
            a = np.sin(dphi / 2) ** 2 + np.cos(phi1) * np.cos(phi2) * np.sin(dlmb / 2) ** 2
            return 2 * R * np.arcsin(np.sqrt(a))

        coords = np.array([data["nodes"][nid] for nid in node_id_order], dtype=float)  # [lon,lat]
        lon = coords[:, 0]
        lat = coords[:, 1]
        De_km = haversine_km(lon[:, None], lat[:, None], lon[None, :], lat[None, :])

        mask = ~np.isfinite(D)
        D[mask] = 1.5 * De_km[mask]

        # ========= 关键新增：如果是 0（且非对角线），用直线距离替换 =========
        np.fill_diagonal(D, 0.0)  # 对角线合法为 0

        bad0 = (D == 0.0) & (~np.eye(D.shape[0], dtype=bool))  # 非对角线的 0 是坏值
        D[bad0] = De_km[bad0]  # 按直线距离替换（km）

        # 保险：如果还有 inf/nan，再用直线距离兜底一次
        bad_inf = ~np.isfinite(D)
        D[bad_inf] = De_km[bad_inf]
        # =============================================================

        data["node_id_order"] = node_id_order
        data["distance_matrix"] = D.tolist()

        # dist=km，所以 speed=km/min
        def kmh_to_kmpm(kmh):
            return kmh / 60.0

        data["parameters"]["Tractor"]["speed"] = kmh_to_kmpm(data["parameters"]["Tractor"]["speed"])
        data["parameters"]["Truck"]["speed"] = kmh_to_kmpm(data["parameters"]["Truck"]["speed"])
        data["parameters"]["Drone"]["speed"] = kmh_to_kmpm(data["parameters"]["Drone"]["speed"])

    # =========================
    # 4) 订单生成（delivery / pickup）
    # =========================
    p_only, d_only, both = mix_ratio
    if p_only < 0 or d_only < 0 or both < 0:
        raise ValueError("mix_ratio 中的比例不能为负数")
    if (p_only + d_only + both) <= 0:
        raise ValueError("mix_ratio 三项之和必须 > 0")

    delivery_orders = []
    pickup_orders = []
    d_idx, p_idx = 1, 1
    w_lo, w_hi = order_weight_range

    def sample_floor() -> int:
        return 1 if rng.random() < floor1_ratio else 0

    for cust_id in customers.keys():
        ctype = _weighted_choice(rng, [("P", p_only), ("D", d_only), ("B", both)])

        if ctype in ("D", "B"):
            delivery_orders.append({
                "id": f"d{d_idx}",
                "destination": cust_id,
                "weight": round(rng.uniform(w_lo, w_hi), 2),
                "time_window": [rng.randint(50, 100), rng.randint(150, 250)],
                "service_time": 8.0,
                "floor": sample_floor()
            })
            d_idx += 1

        if ctype in ("P", "B"):
            pickup_orders.append({
                "id": f"p{p_idx}",
                "origin": cust_id,
                "weight": round(rng.uniform(w_lo, w_hi), 2),
                "time_window": [rng.randint(200, 250), rng.randint(300, 400)],
                "service_time": 8.0,
                "floor": sample_floor()
            })
            p_idx += 1

    # 保底：避免 delivery=0 导致 container 无订单可分配
    if len(delivery_orders) == 0:
        cust_id = next(iter(customers.keys()))
        delivery_orders.append({
            "id": "d1",
            "destination": cust_id,
            "weight": round(rng.uniform(w_lo, w_hi), 2),
            "time_window": [rng.randint(50, 100), rng.randint(150, 250)],
            "service_time": 8.0,
            "floor": sample_floor()
        })

    data["orders"]["delivery"] = {o["id"]: o for o in delivery_orders}
    data["orders"]["pickup"] = {o["id"]: o for o in pickup_orders}

    # ✅ 必须先对齐，再写文件
    align_time_windows_for_same_node(data["orders"], mode="delivery_to_pickup")

    # =========================
    # 5) 集装箱分配（每个集装箱负责若干 delivery）
    # =========================
    order_ids = list(data["orders"]["delivery"].keys())
    rng.shuffle(order_ids)
    per_container = math.ceil(len(order_ids) / num_containers)

    origin_candidates = list(ports.keys())
    if container_origin_allow_hub:
        origin_candidates += list(hubs.keys())

    for i in range(num_containers):
        start_port = rng.choice(origin_candidates)
        assigned_orders = order_ids[i * per_container:(i + 1) * per_container]

        data["containers"][f"c{i + 1}"] = {
            "origin": start_port,
            "orders": assigned_orders,
            "service_time": rng.randint(30, 60),
            "weight": round(sum(data["orders"]["delivery"][oid]["weight"] for oid in assigned_orders), 2)
        }

    # =========================
    # 6) 写文件 + 打印统计
    # =========================
    os.makedirs(os.path.dirname(output_file) or ".", exist_ok=True)
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    print(f"✅ PDPTW + Drones 数据生成成功：{output_file}")
    print(f"车头仓库: {len(depots)} | 斗仓库: {len(trailer_depots)} | 港口: {len(ports)} | 中转站: {len(hubs)} | 顾客: {len(customers)}")
    print(f"送货订单: {len(delivery_orders)} | 取货订单: {len(pickup_orders)} | 集装箱: {len(data['containers'])}")
    print(f"mix_ratio(P:D:B) = {mix_ratio} | floor1_ratio = {floor1_ratio} | container_origin_allow_hub = {container_origin_allow_hub}")

    if use_shenzhen_map:
        print(f"[CHECK] has distance_matrix? {'distance_matrix' in data} | size={len(data.get('distance_matrix', []))}")

    d_floors = [o["floor"] for o in delivery_orders]
    p_floors = [o["floor"] for o in pickup_orders]

    def _ratio_one(arr):
        return (sum(1 for x in arr if x == 1) / len(arr)) if arr else 0.0

    print(f"[STAT] delivery floor=1: {sum(1 for x in d_floors if x == 1)}/{len(d_floors)} = {_ratio_one(d_floors):.3f}")
    print(f"[STAT] pickup   floor=1: {sum(1 for x in p_floors if x == 1)}/{len(p_floors)} = {_ratio_one(p_floors):.3f}")

    return data

def generate_multiple_instances(
    num_instances=5,
    num_ports=1,
    num_hubs=2,
    num_depots=1,
    num_customers=8,
    num_containers=3,
    seed=42,
    map_size=300,
    output_dir="instances",
    file_prefix="pdptw_drones_instance_",
    # 灵敏度参数透传
    mix_ratio: Tuple[float, float, float] = (1.0, 1.0, 1.0),
    floor1_ratio: float = 0.5,
    container_origin_allow_hub: bool = False,
    order_weight_range: Tuple[float, float] = (0.0, 30.0),
):
    """
    一次生成 num_instances 份不同的数据，文件自动编号：
    output_dir/file_prefix001.json, 002.json, ...
    """
    os.makedirs(output_dir, exist_ok=True)

    for i in range(num_instances):
        cur_seed = seed + i   # 每个实例用不同 seed
        filename = f"{file_prefix}{i+1:03d}.json"
        output_path = os.path.join(output_dir, filename)

        print(f"\n====== 生成第 {i+1} 个实例，seed={cur_seed} ======")
        generate_pdptw_drones_instance(
            num_ports=num_ports,
            num_hubs=num_hubs,
            num_depots=num_depots,
            num_customers=num_customers,
            num_containers=num_containers,
            seed=cur_seed,
            map_size=map_size,
            output_file=output_path,
            mix_ratio=mix_ratio,
            floor1_ratio=floor1_ratio,
            container_origin_allow_hub=container_origin_allow_hub,
            order_weight_range=order_weight_range,
        )

if __name__ == "__main__":
    generate_multiple_instances(
        num_instances=10,
        num_ports=1,
        num_hubs=3,
        num_depots=1,
        num_customers=5,
        num_containers=1,
        seed=1,
        map_size=300,
        output_dir=r"真实数据_深圳",
        file_prefix="Pdptw_SZ_5_",
        mix_ratio=(1, 1, 1),       # 这里改成你的灵敏度分析配置
        floor1_ratio=0.5,          # 这里控制 floor=1 占比
        container_origin_allow_hub=False,
        order_weight_range=(0.0, 30.0),
    )

