import os
import json
import glob


def convert_complex_vrp(lines):
    """
    把 complex_vrp_data.txt 的格式，转成你现在用的 pdptw_drones_instance.json 的结构。
    """
    params = {}
    nodes = {}
    depots = []
    trailer_depots = []
    ports = []
    hubs = []
    customers = []
    orders_delivery = {}
    containers = {}
    customer_name_to_order_id = {}
    current = None

    tractor_line = trailer_line = vehicle_line = drone_line = None

    for raw in lines:
        line = raw.strip()
        if not line:
            continue

        # 处理段落标记 [PARAMETERS] / [Tractor] ...
        if line.startswith('[') and line.endswith(']'):
            current = line.strip('[]')
            continue

        # 注释行跳过
        if line.startswith('#'):
            continue

        # ---------- [PARAMETERS] ----------
        if current == 'PARAMETERS':
            k, v = line.split()
            params[k] = v

        # ---------- 车辆参数 ----------
        elif current == 'Tractor':
            # 形如: 2 2 10 5 100000
            tractor_line = [float(x) for x in line.split()]

        elif current == 'Trailer':
            # 形如: 2 20 100000
            trailer_line = [float(x) for x in line.split()]

        elif current == 'Vehicle':
            # 形如: 4 1 10 8 200 10000
            vehicle_line = [float(x) for x in line.split()]

        elif current == 'Drone':
            # 形如: 4 0.2 5 15 70 10000 150
            drone_line = [float(x) for x in line.split()]

        # ---------- [INFRASTRUCTURE] ----------
        elif current == 'INFRASTRUCTURE':
            parts = line.split()
            kind = parts[0]

            if kind == 'TRACTOR_DEPOT':
                # TRACTOR_DEPOT 0 TD_1 2 11
                node_id = int(parts[1])
                x = float(parts[3]); y = float(parts[4])
                nodes[node_id] = [x, y]
                depots.append(node_id)

            elif kind == 'TRAILER_DEPOT':
                # TRAILER_DEPOT 1 TRD_1 3 4
                node_id = int(parts[1])
                x = float(parts[3]); y = float(parts[4])
                nodes[node_id] = [x, y]
                trailer_depots.append(node_id)

            elif kind == 'PORT':
                # PORT 2 P_1 0 4
                node_id = int(parts[1])
                x = float(parts[3]); y = float(parts[4])
                nodes[node_id] = [x, y]
                ports.append(node_id)

            elif kind == 'HUB':
                # HUB 3 H_1 13 16 CT_1,CT_2
                node_id = int(parts[1])
                x = float(parts[3]); y = float(parts[4])
                nodes[node_id] = [x, y]
                hubs.append(node_id)
                # 后面的 CT_1,CT_2 在 CT_ 行再处理

            elif kind == 'CUS':
                # CUS 5 C_1 282 254 36 20 34 131 0
                #       id name  x   y   q  srv  e   l   floor
                _, node_id_str, cname, x, y, q, service, ready, due, floor = parts
                node_id = int(node_id_str)
                x = float(x); y = float(y)
                q = float(q); service = float(service)
                ready = float(ready); due = float(due); floor = int(floor)

                nodes[node_id] = [x, y]
                customers.append(node_id)

                order_id = cname          # 直接用 C_1/C_2 当 order 的 id
                customer_name_to_order_id[cname] = order_id

                orders_delivery[order_id] = {
                    "id": order_id,
                    "destination": node_id,
                    "weight": q,
                    "time_window": [ready, due],
                    "service_time": service,
                    "floor": floor,
                }

            elif kind.startswith("CT_"):
                # CT_1 40 H_1 hub 3 13 16 C_5,C_4,C_2 10
                cid = parts[0]
                # capacity = float(parts[1])  # 如果以后需要，可用
                host_name = parts[2]        # 暂时没用到
                hub_node = int(parts[4])
                xhub = float(parts[5]); yhub = float(parts[6])

                # 防止 hub 坐标还没写入
                if hub_node not in nodes:
                    nodes[hub_node] = [xhub, yhub]

                cust_names = parts[7].split(',')
                service_time = float(parts[8])

                order_ids = [customer_name_to_order_id[name] for name in cust_names]
                weight_sum = sum(orders_delivery[oid]["weight"] for oid in order_ids)

                containers[cid] = {
                    "origin": hub_node,         # 集装箱起点在该 hub
                    "orders": order_ids,        # 里面的订单 id 列表
                    "service_time": service_time,
                    "weight": weight_sum,
                }

    # ---------- 把参数线转成 JSON 里的 parameters ----------
    # [Tractor] 2 2 10 5 100000 -> [数量, 单位运费, 固定, 速度, 最大里程]
    tractor = {}
    if tractor_line:
        _, unit_cost, fixed, speed, maxdist = tractor_line
        tractor = {
            "unit_transportation_cost": unit_cost,
            "fixed fee": fixed,
            "speed": speed,
            "maximum_driving_distance": maxdist,
        }

    # [Trailer] 2 20 100000 -> [数量, 固定, 最大里程]
    trailer = {}
    if trailer_line:
        _, fixed, maxdist = trailer_line
        trailer = {
            "fixed fee": fixed,
            "maximum_driving_distance": maxdist,
        }

    # [Vehicle] 4 1 10 8 200 10000
    #           [数量, 单位运费, 固定, 速度, 载重, 最大里程]
    truck = {}
    if vehicle_line:
        _, unit_cost, fixed, speed, cap, maxdist = vehicle_line
        truck = {
            "unit_transportation_cost": unit_cost,
            "fixed fee": fixed,
            "speed": speed,
            "load_capacity": cap,
            "maximum_driving_distance": maxdist,
        }

    # [Drone] 4 0.2 5 15 70 10000 150
    #         [数量, 单位运费, 固定, 速度, 载重, 最大里程, 电量]
    drone = {}
    if drone_line:
        _, unit_cost, fixed, speed, cap, maxdist, battery = drone_line
        drone = {
            "unit_transportation_cost": unit_cost,
            "fixed fee": fixed,
            "speed": speed,
            "load_capacity": cap,
            "maximum_driving_distance": maxdist,
            "battery_capacity": battery,
        }

    data = {
        "depot_id": depots,              # [0]
        "trailer_depot_id": trailer_depots,  # [1]
        "ports_id": ports,               # [2]
        "hub_id": hubs,                  # [3, 4]
        "customers_id": customers,       # [5..10]

        "nodes": {str(k): v for k, v in nodes.items()},

        "parameters": {
            "Tractor": tractor,
            "Trailer": trailer,
            "Truck": truck,
            "Drone": drone,
        },

        "containers": containers,  # CT_1/CT_2 等

        "orders": {
            "delivery": orders_delivery,  # 只有送货订单
            "pickup": {},                # 原数据没有取货
        },
    }

    return data


def convert_file(input_path, output_path):
    """把单个 txt 文件转成 json 文件"""
    with open(input_path, "r", encoding="utf-8") as f:
        lines = f.readlines()
    data = convert_complex_vrp(lines)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    print(f"已生成: {output_path}")


def batch_convert(input_dir="案例", output_dir=None):
    """
    批量转换：把 input_dir 下所有 .txt 文件都转成 .json
    默认输出到同一个文件夹；也可以传 output_dir 另存到别的目录。
    """
    if output_dir is None:
        output_dir = input_dir

    # 找到该目录下所有 txt 文件
    pattern = os.path.join(input_dir, "*.txt")
    txt_files = glob.glob(pattern)

    if not txt_files:
        print(f"在目录 {input_dir} 下没有找到任何 .txt 文件")
        return

    os.makedirs(output_dir, exist_ok=True)

    for txt_path in txt_files:
        base_name = os.path.splitext(os.path.basename(txt_path))[0]  # e.g. complex_vrp_data_1
        json_name = base_name + ".json"
        json_path = os.path.join(output_dir, json_name)

        convert_file(txt_path, json_path)

if __name__ == "__main__":
    # 假设你的 10 个源数据都在当前目录下的 “案例” 文件夹里
    batch_convert("75顾客-2")
    # 如果你想把 json 放到另外一个文件夹，比如 “输出”
    # batch_convert("案例", "输出")
