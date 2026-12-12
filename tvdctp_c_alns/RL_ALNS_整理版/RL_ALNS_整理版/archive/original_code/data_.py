import json
import random
import math
import os
from typing import Tuple, List, Dict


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
    # floor=1 占比（对所有生成的订单统一生效；你也可拆成 delivery/pickup 两个比例）
    floor1_ratio: float = 0.5,
    # 是否允许 container origin 从 hubs 选（默认 False：只从 ports 选，更符合港口语义）
    container_origin_allow_hub: bool = False,
    # 订单重量范围（可选调参）
    order_weight_range: Tuple[float, float] = (0.0, 30.0),
):
    rng = random.Random(seed)

    # === 坐标生成 ===
    def rand_xy(x_range, y_range):
        return [rng.randint(*x_range), rng.randint(*y_range)]

    # 车头仓库（tractor 起点）
    depots = {i + 100: rand_xy((0, 20), (0, 20)) for i in range(num_depots)}

    # 斗仓库（trailer 起点）——仅作为节点坐标使用
    trailer_depots = {i + 300: rand_xy((0, 20), (0, 20)) for i in range(num_depots)}

    # 港口（集装箱起点）
    ports = {i + 500: rand_xy((0, 40), (0, 40)) for i in range(num_ports)}

    # 中转站（hub）
    hubs = {i + 700: rand_xy((10, 50), (10, 50)) for i in range(num_hubs)}

    # 顾客节点
    customers = {i + 900: rand_xy((180, map_size), (180, map_size)) for i in range(num_customers)}

    # === 车辆与基本参数 ===
    data = {
        # 方便其他模块使用的锚点
        "depot_id": list(depots.keys()),
        "trailer_depot_id": list(trailer_depots.keys()),
        "ports_id": list(ports.keys()),
        "hub_id": list(hubs.keys()),
        "customers_id": list(customers.keys()),

        "nodes": {},

        # 所有vehicle的基本参数
        "parameters": {
            "Tractor": {
                "unit_transportation_cost": 0.79,
                "fixed fee": 10,
                "speed": 40,
                "maximum_driving_distance": 100000
            },
            "Trailer": {
                "fixed fee": 20,
                "maximum_driving_distance": 100000
            },
            "Truck": {
                "unit_transportation_cost": 0.79,
                "fixed fee": 10,
                "speed": 40,
                "load_capacity": 500,
                "maximum_driving_distance": 10000
            },
            "Drone": {
                "unit_transportation_cost": 0.07,
                "fixed fee": 5,
                "speed": 80,
                "load_capacity": 90,
                "maximum_driving_distance": 10000,
                "battery_capacity": 13.8
            }
        },

        "containers": {},
        "orders": {"delivery": {}, "pickup": {}}
    }

    # === 所有节点集合  ===
    all_nodes = {}
    all_nodes.update(depots)
    all_nodes.update(trailer_depots)
    all_nodes.update(ports)
    all_nodes.update(hubs)
    all_nodes.update(customers)
    data["nodes"] = {int(k): v for k, v in all_nodes.items()}

    # === 灵敏度分析：对每个 customer 先分配类型 ===
    # mix_ratio = (Pick-only, Delivery-only, Both)
    p_only, d_only, both = mix_ratio
    if p_only < 0 or d_only < 0 or both < 0:
        raise ValueError("mix_ratio 中的比例不能为负数")
    if (p_only + d_only + both) <= 0:
        raise ValueError("mix_ratio 三项之和必须 > 0")

    # === 生成订单 ===
    delivery_orders = []
    pickup_orders = []
    d_idx = 1
    p_idx = 1

    w_lo, w_hi = order_weight_range

    for cust_id in customers.keys():
        ctype = _weighted_choice(
            rng,
            [("P", p_only), ("D", d_only), ("B", both)]
        )

        # floor 分配：按 floor1_ratio 控制 1 的概率
        def sample_floor() -> int:
            return 1 if rng.random() < floor1_ratio else 0

        # delivery-only 或 both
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

        # pickup-only 或 both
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
        # 强行把第一个客户设为 delivery（不会影响你“总体比例”太多，且保证数据可用）
        cust_id = next(iter(customers.keys()))
        delivery_orders.append({
            "id": "d1",
            "destination": cust_id,
            "weight": round(rng.uniform(w_lo, w_hi), 2),
            "time_window": [rng.randint(50, 100), rng.randint(150, 250)],
            "service_time": 8.0,
            "floor": 1 if rng.random() < floor1_ratio else 0
        })

    data["orders"]["delivery"] = {o["id"]: o for o in delivery_orders}
    data["orders"]["pickup"] = {o["id"]: o for o in pickup_orders}

    # === 集装箱（每个集装箱负责若干送货订单） ===
    order_ids = list(data["orders"]["delivery"].keys())
    rng.shuffle(order_ids)
    per_container = math.ceil(len(order_ids) / num_containers)

    origin_candidates = list(ports.keys())
    if container_origin_allow_hub:
        origin_candidates += list(hubs.keys())

    for i in range(num_containers):
        start_port = rng.choice(origin_candidates)
        assigned_orders = order_ids[i * per_container:(i + 1) * per_container]

        data["containers"][f"c{i+1}"] = {
            "origin": start_port,
            "orders": assigned_orders,
            "service_time": rng.randint(30, 60),  # min
            "weight": round(sum(data["orders"]["delivery"][oid]["weight"] for oid in assigned_orders), 2)
        }

    # === 输出 JSON 文件 ===
    os.makedirs(os.path.dirname(output_file) or ".", exist_ok=True)
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    # === 打印统计 ===
    print(f"✅ PDPTW + Drones 数据生成成功：{output_file}")
    print(f"车头仓库: {len(depots)} | 斗仓库: {len(trailer_depots)} | 港口: {len(ports)} | 中转站: {len(hubs)} | 顾客: {len(customers)}")
    print(f"送货订单: {len(delivery_orders)} | 取货订单: {len(pickup_orders)} | 集装箱: {len(data['containers'])}")
    print(f"mix_ratio(P:D:B) = {mix_ratio} | floor1_ratio = {floor1_ratio} | container_origin_allow_hub = {container_origin_allow_hub}")

    # === 统计 floor=1 比例（验证 floor1_ratio 是否生效）===
    d_floors = [o["floor"] for o in delivery_orders]
    p_floors = [o["floor"] for o in pickup_orders]

    def _ratio_one(arr):
        return (sum(1 for x in arr if x == 1) / len(arr)) if arr else 0.0

    print(f"[STAT] delivery floor=1: {sum(1 for x in d_floors if x == 1)}/{len(d_floors)} = {_ratio_one(d_floors):.3f}")
    print(f"[STAT] pickup   floor=1: {sum(1 for x in p_floors if x == 1)}/{len(p_floors)} = {_ratio_one(p_floors):.3f}")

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
    # 示例：Pick:Delivery:Both = 1:5:1
    # floor=1 占比 100%
    generate_multiple_instances(
        num_instances=5,
        num_ports=2,
        num_hubs=3,
        num_depots=2,
        num_customers=50,
        num_containers=5,
        seed=1,
        map_size=300,
        output_dir=r"灵敏度分析_P_D",
        file_prefix="Pdptw_DC_90_",
        mix_ratio=(1, 1, 1),       # 这里改成你的灵敏度分析配置
        floor1_ratio=0.5,          # 这里控制 floor=1 占比
        container_origin_allow_hub=False,
        order_weight_range=(0.0, 30.0),
    )

