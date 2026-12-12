# ==============================
# problem_def.py  (新版 JSON 适配)
# ==============================
import json
import math
from typing import Dict, List, Tuple
import numpy as np

class _RowView:
    def __init__(self, parent, idx_i): self.parent, self.idx_i = parent, idx_i
    def __getitem__(self, j):
        idx_j = self.parent.id2idx[j]
        return float(self.parent.arr[self.idx_i, idx_j])

class IdMappedMatrix:
    """支持用‘原始节点ID’做两次下标访问的矩阵视图：M[i][j]"""
    def __init__(self, arr: np.ndarray, id2idx: dict[int,int]):
        self.arr = arr
        self.id2idx = id2idx
    def __getitem__(self, i):  # 第一层 []
        return _RowView(self, self.id2idx[i])

class TimeMatrixView:
    """基于距离矩阵 + 速度的懒时间矩阵视图：T[i][j] = dist[i][j] / speed"""
    def __init__(self, dist_parent: IdMappedMatrix, speed: float):
        self.dist_parent = dist_parent
        self.speed = max(float(speed), 1e-6)
        self.id2idx = dist_parent.id2idx  # 供外部兼容
    def __getitem__(self, i):
        return _TimeRowView(self, self.dist_parent.id2idx[i])

class _TimeRowView:
    def __init__(self, parent, idx_i): self.parent, self.idx_i = parent, idx_i
    def __getitem__(self, j):
        idx_j = self.parent.id2idx[j]
        return float(self.parent.dist_parent.arr[self.idx_i, idx_j] / self.parent.speed)

class PDPTWInstance:
    """
    PDPTW + Drones instance container (JSON 新版字段适配)。

    主要变化与约定：
    - depot_id / trailer_depot_id / ports_id / hub_id 由“单值”改为“ID 列表”。
      * 提供同名复数属性：depot_ids / trailer_depot_ids / port_ids / hub_ids
      * 仍然保留单值别名：depot_id / trailer_depot_id / hub_id —— 取对应列表的第一个元素，便于向后兼容。
    - parameters 统一承载各类车辆的 cost / speed / capacity / max_distance / battery（Drone）。
    - 保留 orders = {"delivery":{...}, "pickup":{...}} 的分层结构与 floor 字段。
    - 计算：
      * dist_matrix 仍为欧氏距离。
      * travel_time_matrix_by_type: 根据不同车辆速度分别给出时间矩阵；
        仍保留 travel_time_matrix（=卡车 Vehicle 速度）以兼容旧代码。
    - containers: 仅给出 origin；目的 hub 在启发式构造时再决定（可选最近 hub）。
    """

    # ---------- 基础 ----------
    def __init__(self, json_path: str = None):
        # 节点 & 几何
        self.nodes: Dict[int, Tuple[float, float]] = {}
        self.dist_matrix: List[List[float]] = []
        self.travel_time_matrix: List[List[float]] = []  # 兼容旧代码，按卡车速度
        self.travel_time_matrix_by_type: Dict[str, List[List[float]]] = {}

        # 多 depot/hub 支持（列表 + 兼容单值别名）
        self.depot_ids: List[int] = []
        self.trailer_depot_ids: List[int] = []
        self.port_ids: List[int] = []
        self.hub_ids: List[int] = []

        # 单值别名（向后兼容旧逻辑）
        self.depot_id: int | None = None
        self.trailer_depot_id: int | None = None
        self.hub_id: int | None = None

        # 车辆/参数
        self.fixed_costs = {"tractor": 0.0, "truck": 0.0, "drone": 0.0}
        self.distance_cost = {"tractor": 0.0, "truck": 0.0, "drone": 0.0}
        self.max_distance = {"tractor": None, "truck": None, "drone": None}
        self.truck_capacity = 0.0
        self.trailer_capacity = 0.0
        self.max_drones_per_truck = 3

        # 无人机参数
        # 统一为一个通用类型名："default"
        self.drone_types = ["default"]
        self.drone_battery = {"default": 0.0}
        self.drone_energy_per_km = {"default": 0.0}
        self.drone_payload_capacity = {"default": 0.0}
        self.drone_speed = {"default": 1.0}

        # 问题实体
        self.containers: Dict[str, dict] = {}
        self.orders = {"delivery": {}, "pickup": {}}

        # 反向索引
        self.delivery_node_to_order: Dict[int, str] = {}
        self.pickup_node_to_order: Dict[int, str] = {}
        self.order_to_container: Dict[str, str] = {}

        if json_path:
            self.load_from_json(json_path)

    # ---------- 加载 JSON ----------
    def load_from_json(self, path: str):
        with open(path, "r", encoding="utf-8") as f:
            j = json.load(f)

        # --- 基础 ID 列表 ---
        self.depot_ids = list(map(int, j.get("depot_id", [])))
        self.trailer_depot_ids = list(map(int, j.get("trailer_depot_id", [])))
        self.port_ids = list(map(int, j.get("ports_id", [])))
        self.hub_ids = list(map(int, j.get("hub_id", [])))

        # 单值别名（取第一个，若存在）
        self.depot_id = self.depot_ids[0] if self.depot_ids else None
        self.trailer_depot_id = self.trailer_depot_ids[0] if self.trailer_depot_ids else None
        self.hub_id = self.hub_ids[0] if self.hub_ids else None

        # --- 节点 & 几何（紧凑矩阵 + 原ID访问视图）---
        self.nodes = {int(k): (float(v[0]), float(v[1])) for k, v in j["nodes"].items()}

        # 优先使用真实路网距离矩阵（米）
        if "distance_matrix" in j and "node_id_order" in j:
            node_ids = list(map(int, j["node_id_order"]))
            id2idx = {nid: idx for idx, nid in enumerate(node_ids)}
            dist_arr = np.array(j["distance_matrix"], dtype=np.float64)
            # 保护：确保形状正确
            assert dist_arr.shape == (len(node_ids), len(node_ids))
            self.dist_matrix = IdMappedMatrix(dist_arr, id2idx)
        else:
            # 回退：欧氏距离（你原来的逻辑）
            node_ids = sorted(self.nodes.keys())
            id2idx = {nid: idx for idx, nid in enumerate(node_ids)}
            coords = np.array([self.nodes[nid] for nid in node_ids], dtype=np.float64)  # (N,2)
            dx = coords[:, 0][:, None] - coords[:, 0][None, :]
            dy = coords[:, 1][:, None] - coords[:, 1][None, :]
            dist_arr = np.sqrt(dx * dx + dy * dy)
            self.dist_matrix = IdMappedMatrix(dist_arr, id2idx)

        # dist_matrix 支持 data.dist_matrix[原ID][原ID]
        self.dist_matrix = IdMappedMatrix(dist_arr, id2idx)

        # --- parameters → 成本/速度/容量/续航 ---
        prm = j.get("parameters", {})
        # Tractor
        if "Tractor" in prm:
            t = prm["Tractor"]
            self.distance_cost["tractor"] = float(t.get("unit_transportation_cost", 0.0))
            self.fixed_costs["tractor"] = float(t.get("fixed fee", 0.0))
            tractor_speed = float(t.get("speed", 1.0))
            self.max_distance["tractor"] = float(t.get("maximum_driving_distance", 0.0))
        else:
            tractor_speed = 1.0
        # Trailer（仅容量/固定费用于后续拓展）
        if "Trailer" in prm:
            trl = prm["Trailer"]
            self.fixed_costs.setdefault("trailer", float(trl.get("fixed fee", 0.0)))
            self.trailer_capacity = float(trl.get("load_capacity", 0.0)) if "load_capacity" in trl else self.trailer_capacity
        # Truck
        if "Truck" in prm:
            v = prm["Truck"]
            self.distance_cost["truck"] = float(v.get("unit_transportation_cost", 0.0))
            self.fixed_costs["truck"] = float(v.get("fixed fee", 0.0))
            truck_speed = float(v.get("speed", 1.0))
            self.truck_capacity = float(v.get("load_capacity", 0.0))
            self.max_distance["truck"] = float(v.get("maximum_driving_distance", 0.0))
        else:
            truck_speed = 1.0
        # Drone
        if "Drone" in prm:
            d = prm["Drone"]
            self.distance_cost["drone"] = float(d.get("unit_transportation_cost", 0.0))
            self.fixed_costs["drone"] = float(d.get("fixed fee", 0.0))
            drone_speed = float(d.get("speed", 1.0))
            self.drone_payload_capacity["default"] = float(d.get("load_capacity", 0.0))
            self.max_distance["drone"] = float(d.get("maximum_driving_distance", 0.0))
            self.drone_battery["default"] = float(d.get("battery_capacity", 0.0))
            # 简单能耗系数：如未提供，给出一个保守默认值
            self.drone_energy_per_km["default"] = float(d.get("energy_per_km", 1.0))
        else:
            drone_speed = 1.0

        # --- travel time matrices：用“懒视图”，不复制大矩阵 ---
        self.travel_time_matrix_by_type = {
            "tractor": TimeMatrixView(self.dist_matrix, tractor_speed),
            "truck": TimeMatrixView(self.dist_matrix, truck_speed),
            "drone": TimeMatrixView(self.dist_matrix, drone_speed),
        }
        self.travel_time_matrix = self.travel_time_matrix_by_type["truck"]  # 兼容旧代码

        # --- containers --- （仅 origin，destination 在构造时再指定）
        self.containers.clear()
        for cid, c in j.get("containers", {}).items():
            self.containers[str(cid)] = {
                "origin": int(c["origin"]),
                "orders": list(c.get("orders", [])),
                "weight": float(c.get("weight", 0.0)),
                "service_time": float(c.get("service_time", 0.0)),
                # 可在构造初解时填入："assigned_hub": int
            }

        # --- orders ---
        self.orders = {"delivery": {}, "pickup": {}}
        self.delivery_node_to_order.clear()
        self.pickup_node_to_order.clear()
        ords = j.get("orders", {})
        for oid, o in ords.get("delivery", {}).items():
            self.orders["delivery"][oid] = {
                "destination": int(o["destination"]),
                "weight": float(o["weight"]),
                "time_window": o.get("time_window", None),
                "service_time": float(o.get("service_time", 0.0)),
                "floor": int(o.get("floor", 0)),
            }
            self.delivery_node_to_order[int(o["destination"])] = oid
        for oid, o in ords.get("pickup", {}).items():
            self.orders["pickup"][oid] = {
                "origin": int(o["origin"]),
                "weight": float(o["weight"]),
                "time_window": o.get("time_window", None),
                "service_time": float(o.get("service_time", 0.0)),
                "floor": int(o.get("floor", 0)),
            }
            self.pickup_node_to_order[int(o["origin"])] = oid

        # --- 订单-集装箱反向映射 ---
        self.order_to_container.clear()
        for cid, cinfo in self.containers.items():
            for oid in cinfo.get("orders", []):
                self.order_to_container[oid] = cid

        for oid, o in self.orders.items():  # o 里应有 pickup_node / delivery_node 或 destination 等字段
            if "pickup_node" in o:
                self.pickup_node_to_order[int(o["pickup_node"])] = oid
            if "delivery_node" in o:
                self.delivery_node_to_order[int(o["delivery_node"])] = oid
            # 如果你 delivery 用的是 destination 字段：
            if "destination" in o:
                self.delivery_node_to_order[int(o["destination"])] = oid

    # ---------- 工具 ----------
    def get_tt(self, vtype: str):
        """按车辆类型获得时间矩阵。"""
        return self.travel_time_matrix_by_type.get(vtype, self.travel_time_matrix)

    def find_order_by_pickup_node(self, node: int):
        return self.pickup_node_to_order.get(int(node), None)

    def find_order_by_delivery_node(self, node: int):
        return self.delivery_node_to_order.get(int(node), None)

    def find_container_for_order(self, order_id: str):
        return self.order_to_container.get(order_id)