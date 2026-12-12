# json_to_txt_complex_vrp.py
# -*- coding: utf-8 -*-
"""
反向转换：pdptw_drones_instance.json  ->  complex_vrp_data.txt

对齐你现有 convert_complex_vrp(lines) 的解析格式：
- [PARAMETERS]
- [Tractor]  1 unit_cost fixed speed max_dist
- [Trailer]  1 fixed max_dist
- [Vehicle]  1 unit_cost fixed speed capacity max_dist
- [Drone]    1 unit_cost fixed speed capacity max_dist battery
- [INFRASTRUCTURE]
    TRACTOR_DEPOT id TD_i x y
    TRAILER_DEPOT id TRD_i x y
    PORT id P_i x y
    HUB id H_i x y
    CUS id order_id x y q service ready due floor
    CT_x cap HUB hub_id x y order1,order2,... service_time

注意：
- 原始 txt 格式本身没有 pickup 段；因此本反向脚本默认只导出 delivery（与正向一致）。
- nodes 坐标如果是经纬度也照样原样输出（你正向只是 float 读入，不限制坐标意义）。
"""

import os
import json
import glob
from typing import Dict, Any, List, Tuple


def _ensure_int_keys_nodes(nodes: Dict[Any, Any]) -> Dict[int, Tuple[float, float]]:
    """将 data['nodes'] 的 key 转成 int，value 转成 (float, float)"""
    out = {}
    for k, v in nodes.items():
        nid = int(k)
        if not (isinstance(v, (list, tuple)) and len(v) >= 2):
            raise ValueError(f"nodes[{k}] 坐标格式不对，应为 [x,y]，得到: {v}")
        out[nid] = (float(v[0]), float(v[1]))
    return out


def json_to_complex_vrp_txt(data: dict) -> str:
    """
    将 pdptw_drones_instance.json 数据 dict 反向转换为 complex_vrp_data.txt 的文本内容
    """
    lines: List[str] = []

    # ------------------------------
    # [PARAMETERS]
    # ------------------------------
    lines.append("[PARAMETERS]")
    # 正向只按 "k v" 读入，不做强约束；这里给一套最基础的占位参数
    nodes_cnt = len(data.get("nodes", {}))
    lines.append(f"DIMENSION {nodes_cnt}")
    lines.append("EDGE_WEIGHT_TYPE EUC_2D")
    lines.append("")

    prm = data.get("parameters", {})
    tractor = prm.get("Tractor", {})
    trailer = prm.get("Trailer", {})
    truck = prm.get("Truck", {})
    drone = prm.get("Drone", {})

    # ------------------------------
    # [Tractor]
    # ------------------------------
    if tractor:
        lines.append("[Tractor]")
        # 你正向把第一列数量丢掉了；这里固定写 1
        lines.append(
            "1 {unit} {fixed} {speed} {maxd}".format(
                unit=float(tractor.get("unit_transportation_cost", 0.0)),
                fixed=float(tractor.get("fixed fee", 0.0)),
                speed=float(tractor.get("speed", 1.0)),
                maxd=float(tractor.get("maximum_driving_distance", 0.0)),
            )
        )
        lines.append("")

    # ------------------------------
    # [Trailer]
    # ------------------------------
    if trailer:
        lines.append("[Trailer]")
        lines.append(
            "1 {fixed} {maxd}".format(
                fixed=float(trailer.get("fixed fee", 0.0)),
                maxd=float(trailer.get("maximum_driving_distance", 0.0)),
            )
        )
        lines.append("")

    # ------------------------------
    # [Vehicle] (Truck)
    # ------------------------------
    if truck:
        lines.append("[Vehicle]")
        lines.append(
            "1 {unit} {fixed} {speed} {cap} {maxd}".format(
                unit=float(truck.get("unit_transportation_cost", 0.0)),
                fixed=float(truck.get("fixed fee", 0.0)),
                speed=float(truck.get("speed", 1.0)),
                cap=float(truck.get("load_capacity", 0.0)),
                maxd=float(truck.get("maximum_driving_distance", 0.0)),
            )
        )
        lines.append("")

    # ------------------------------
    # [Drone]
    # ------------------------------
    if drone:
        lines.append("[Drone]")
        lines.append(
            "1 {unit} {fixed} {speed} {cap} {maxd} {bat}".format(
                unit=float(drone.get("unit_transportation_cost", 0.0)),
                fixed=float(drone.get("fixed fee", 0.0)),
                speed=float(drone.get("speed", 1.0)),
                cap=float(drone.get("load_capacity", 0.0)),
                maxd=float(drone.get("maximum_driving_distance", 0.0)),
                bat=float(drone.get("battery_capacity", 0.0)),
            )
        )
        lines.append("")

    # ------------------------------
    # [INFRASTRUCTURE]
    # ------------------------------
    lines.append("[INFRASTRUCTURE]")

    nodes = _ensure_int_keys_nodes(data.get("nodes", {}))

    # 1) depots / trailer_depots / ports / hubs
    depot_ids = [int(x) for x in data.get("depot_id", [])]
    trailer_depot_ids = [int(x) for x in data.get("trailer_depot_id", [])]
    port_ids = [int(x) for x in data.get("ports_id", [])]
    hub_ids = [int(x) for x in data.get("hub_id", [])]

    for i, nid in enumerate(depot_ids, start=1):
        x, y = nodes[nid]
        lines.append(f"TRACTOR_DEPOT {nid} TD_{i} {x} {y}")

    for i, nid in enumerate(trailer_depot_ids, start=1):
        x, y = nodes[nid]
        lines.append(f"TRAILER_DEPOT {nid} TRD_{i} {x} {y}")

    for i, nid in enumerate(port_ids, start=1):
        x, y = nodes[nid]
        lines.append(f"PORT {nid} P_{i} {x} {y}")

    for i, nid in enumerate(hub_ids, start=1):
        x, y = nodes[nid]
        lines.append(f"HUB {nid} H_{i} {x} {y}")

    # 2) customers：按 delivery 订单导出 CUS 行
    orders_delivery = data.get("orders", {}).get("delivery", {})
    # 为了让输出稳定：按 destination id 排序（你也可以改成按 oid 排序）
    delivery_items = []
    for oid, o in orders_delivery.items():
        dest = int(o["destination"])
        delivery_items.append((dest, str(oid), o))
    delivery_items.sort(key=lambda t: (t[0], t[1]))

    for dest, oid, o in delivery_items:
        x, y = nodes[dest]
        q = float(o.get("weight", 0.0))
        srv = float(o.get("service_time", 0.0))
        tw = o.get("time_window", [0.0, 0.0])
        if not (isinstance(tw, (list, tuple)) and len(tw) == 2):
            tw = [0.0, 0.0]
        ready = float(tw[0])
        due = float(tw[1])
        floor = int(o.get("floor", 0))

        # 格式对齐你正向解析：
        # CUS node_id cname x y q service ready due floor
        lines.append(f"CUS {dest} {oid} {x} {y} {q} {srv} {ready} {due} {floor}")

    # 3) containers：导出 CT_ 行（如果 cid 不是 CT_1 这种也没关系，正向用 parts[0] 当 cid）
    containers = data.get("containers", {})
    # 稳定输出：按容器 id 排序
    for cid in sorted(containers.keys()):
        c = containers[cid]
        hub_node = int(c["origin"])
        xhub, yhub = nodes[hub_node]

        order_ids = c.get("orders", [])
        if not isinstance(order_ids, list):
            order_ids = list(order_ids)

        orders_in = ",".join(map(str, order_ids))
        srv = float(c.get("service_time", 0.0))
        cap = float(c.get("weight", 0.0))

        # 对齐你正向解析：CT_1 40 H_1 hub 3 13 16 C_5,C_4,C_2 10
        # 其中 parts[2] host_name 不用；parts[3] 也不用；parts[4] 才是 hub_node
        # 所以我们写："{cid} {cap} H_1 hub {hub_node} {xhub} {yhub} {orders_in} {srv}"
        # 这里 host_name 固定写 H_1，type 固定写 hub
        lines.append(f"{cid} {cap} H_1 hub {hub_node} {xhub} {yhub} {orders_in} {srv}")

    return "\n".join(lines) + "\n"


def convert_file(json_path: str, txt_path: str) -> None:
    """单文件：json -> txt"""
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    txt = json_to_complex_vrp_txt(data)
    os.makedirs(os.path.dirname(txt_path) or ".", exist_ok=True)
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(txt)
    print(f"已生成: {txt_path}")


def batch_convert(input_dir: str, output_dir: str | None = None) -> None:
    """
    批量：把 input_dir 下所有 .json 转为 .txt
    """
    if output_dir is None:
        output_dir = input_dir
    os.makedirs(output_dir, exist_ok=True)

    pattern = os.path.join(input_dir, "*.json")
    json_files = glob.glob(pattern)

    if not json_files:
        print(f"在目录 {input_dir} 下没有找到任何 .json 文件")
        return

    for jp in json_files:
        base = os.path.splitext(os.path.basename(jp))[0]
        tp = os.path.join(output_dir, base + ".txt")
        convert_file(jp, tp)


if __name__ == "__main__":
    # ===== 用法示例 =====
    # 1) 单文件
    # convert_file(r"75顾客-2\complex_vrp_data_75_001.json", r"75顾客-2\complex_vrp_data_75_001.txt")

    # 2) 批量（把目录下所有 json 都转成 txt）
    batch_convert(r"15顾客点")
