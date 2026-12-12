"""Validated instance loading, order indexes and explicit distance/time units."""

import json
import math
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Order:
    id: str
    kind: str
    node: int
    weight: float
    earliest: float
    latest: float
    service: float
    floor: int


@dataclass(frozen=True)
class Vehicle:
    fixed_cost: float
    distance_cost: float
    speed: float
    capacity: float
    max_distance: float
    battery: float = math.inf


def haversine(a, b):
    lon1, lat1, lon2, lat2 = map(math.radians, (*a, *b))
    value = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return 6371.0 * 2 * math.asin(math.sqrt(min(1.0, max(0.0, value))))


class PDPTWInstance:
    """All times use the input time-window unit; all distances use km or legacy units.

    Auto profile: road matrix -> km and km/min (verified original generator);
    Euclidean -> original dist/speed convention. Explicit metadata or CLI overrides
    can convert coordinates in metres and speeds in km/h into km and minutes.
    """

    def __init__(self, path, *, distance_unit="auto", speed_unit="auto", range_unit="auto"):
        self.path = Path(path).resolve()
        raw = json.loads(self.path.read_text(encoding="utf-8-sig"))
        self.raw = raw
        self.nodes = {int(k): tuple(map(float, v)) for k, v in raw["nodes"].items()}
        if not self.nodes or any(len(v) != 2 or not all(map(math.isfinite, v)) for v in self.nodes.values()):
            raise ValueError("nodes must contain finite two-dimensional coordinates")
        def ids(key):
            value = raw.get(key, [])
            return [int(value)] if isinstance(value, (int, str)) else list(map(int, value))
        self.depots, self.trailer_depots, self.hubs = ids("depot_id"), ids("trailer_depot_id"), ids("hub_id")
        if not self.hubs:
            raise ValueError("At least one hub_id is required")
        self.depot_id = self.depots[0] if self.depots else self.hubs[0]
        self.trailer_depot_id = self.trailer_depots[0] if self.trailer_depots else self.depot_id
        self.hub_id = self.hubs[0]
        if any(n not in self.nodes for n in self.depots + self.trailer_depots + self.hubs):
            raise ValueError("Depot/hub IDs must exist in nodes")
        road = "distance_matrix" in raw
        units = raw.get("units", {})
        self.distance_unit = (units.get("distance", "km" if road else "legacy")
                              if distance_unit == "auto" else distance_unit)
        self.speed_unit = (units.get("speed", "km/min" if road else "legacy")
                           if speed_unit == "auto" else speed_unit)
        self.range_unit = (units.get("max_distance", "legacy")
                           if range_unit == "auto" else range_unit)
        if self.distance_unit not in {"km", "m", "legacy"} or self.speed_unit not in {"km/h", "km/min", "legacy"} or self.range_unit not in {"km", "m", "legacy"}:
            raise ValueError("Unsupported distance, speed or range unit")
        self.distance_label = "legacy" if self.distance_unit == "legacy" else "km"
        scale = 0.001 if self.distance_unit == "m" else 1.0
        node_ids = sorted(self.nodes)
        self.id2idx = {n: i for i, n in enumerate(node_ids)}
        self.road_distances, self.air_distances = {}, {}
        if road:
            order = list(map(int, raw["node_id_order"]))
            matrix = raw["distance_matrix"]
            if len(set(order)) != len(order) or set(order) != set(node_ids) or len(matrix) != len(order) or any(len(r) != len(order) for r in matrix):
                raise ValueError("distance_matrix/node_id_order do not match nodes")
            matrix_idx = {n: i for i, n in enumerate(order)}
        coordinate_system = raw.get("coordinate_system", "lonlat" if road else "cartesian")
        if coordinate_system not in {"lonlat", "cartesian"}:
            raise ValueError("coordinate_system must be lonlat or cartesian")
        if coordinate_system == "lonlat" and any(not (-180 <= v[0] <= 180 and -90 <= v[1] <= 90) for v in self.nodes.values()):
            raise ValueError("Invalid longitude/latitude")
        for a in node_ids:
            for b in node_ids:
                air = haversine(self.nodes[a], self.nodes[b]) if coordinate_system == "lonlat" else math.dist(self.nodes[a], self.nodes[b]) * scale
                ground = float(matrix[matrix_idx[a]][matrix_idx[b]]) * scale if road else air
                if not math.isfinite(ground) or ground < 0:
                    raise ValueError(f"Invalid road distance at {a}->{b}; repair the input matrix")
                self.road_distances[a, b], self.air_distances[a, b] = ground, air
        self.vehicles = {}
        parameters = raw["parameters"]
        for kind in ("tractor", "truck", "drone"):
            p = parameters.get(kind.capitalize(), {})
            speed = float(p.get("speed", 1))
            if self.speed_unit == "km/h":
                speed /= 60
            values = [float(p.get("fixed fee", 0)), float(p.get("unit_transportation_cost", 0)), speed,
                      float(p.get("load_capacity", math.inf)), float(p.get("maximum_driving_distance", math.inf)),
                      float(p.get("battery_capacity", math.inf))]
            if any(math.isnan(v) or v < 0 for v in values) or not math.isfinite(speed) or speed <= 0:
                raise ValueError(f"Invalid {kind} vehicle parameters")
            if any(not math.isfinite(v) for v in values[:2]):
                raise ValueError(f"{kind} costs must be finite")
            # Historical generators store range=10000 with no unit. Preserve it
            # unless the caller supplies units.max_distance or --range-unit.
            if self.range_unit == "m":
                values[4] /= 1000
            self.vehicles[kind] = Vehicle(*values)
        self.max_drones_per_truck = int(raw.get("max_drones_per_truck", 3))
        if self.max_drones_per_truck < 0:
            raise ValueError("max_drones_per_truck must be nonnegative")
        energy = parameters.get("Drone", {})
        self.energy_load = float(energy.get("energy_load_coefficient", 0.217))
        self.energy_base = float(energy.get("energy_base_coefficient", 0.185))
        if any(not math.isfinite(v) or v < 0 for v in (self.energy_load, self.energy_base)):
            raise ValueError("Energy coefficients must be finite and nonnegative")
        self.orders, self.node_orders = {}, defaultdict(list)
        for kind, key in (("delivery", "destination"), ("pickup", "origin")):
            for oid, o in raw["orders"].get(kind, {}).items():
                tw = o.get("time_window") or [0, math.inf]
                order = Order(str(oid), kind, int(o[key]), float(o["weight"]),
                              float(tw[0]), float(tw[1]), float(o.get("service_time", 0)), int(o.get("floor", 0)))
                if order.node not in self.nodes or order.weight < 0 or order.service < 0 or order.latest < order.earliest or not all(math.isfinite(v) for v in (order.weight, order.service, order.earliest)) or math.isnan(order.latest):
                    raise ValueError(f"Invalid {kind} order {oid}")
                self.orders[kind, str(oid)] = order
                self.node_orders[order.node].append(order)
        self.customers = sorted(self.node_orders)
        if set(self.customers) & set(self.depots + self.trailer_depots + self.hubs):
            raise ValueError("Customer nodes must not be depots or hubs")
        self.containers = {}
        self.order_to_container = {}
        for cid, c in raw.get("containers", {}).items():
            origin = int(c["origin"])
            if origin not in self.nodes:
                raise ValueError(f"Container {cid} origin does not exist")
            hub = int(c["assigned_hub"]) if "assigned_hub" in c else min(self.hubs, key=lambda h: (self.distance("tractor", origin, h), h))
            if hub not in self.hubs:
                raise ValueError(f"Container {cid} assigned_hub is not a hub")
            service = float(c.get("service_time", 0))
            weight = float(c.get("weight", 0))
            if not all(math.isfinite(v) and v >= 0 for v in (service, weight)):
                raise ValueError(f"Invalid container {cid} service time")
            self.containers[str(cid)] = dict(c, origin=origin, assigned_hub=hub, service_time=service, weight=weight)
            for oid in c.get("orders", []):
                # Only delivery orders depend on outbound containers.
                if ("delivery", str(oid)) in self.orders:
                    if str(oid) in self.order_to_container:
                        raise ValueError(f"Delivery order {oid} assigned to multiple containers")
                    self.order_to_container[str(oid)] = str(cid)

    def distance(self, kind, a, b):
        return (self.air_distances if kind == "drone" else self.road_distances)[a, b]

    def weights(self, node):
        orders = self.node_orders[node]
        return (sum(o.weight for o in orders if o.kind == "delivery"),
                sum(o.weight for o in orders if o.kind == "pickup"))

    def drone_only(self, node):
        return any(o.floor == 1 for o in self.node_orders[node])

    def required_hubs(self, node):
        return {self.containers[self.order_to_container[o.id]]["assigned_hub"]
                for o in self.node_orders[node] if o.kind == "delivery" and o.id in self.order_to_container}

    def preferred_hub(self, node):
        required = self.required_hubs(node)
        return min(required or self.hubs, key=lambda h: (self.distance("truck", h, node), h))

    def summary(self):
        return {"nodes": len(self.nodes), "customers": len(self.customers), "orders": len(self.orders),
                "containers": len(self.containers), "road_matrix": "distance_matrix" in self.raw,
                "units": {"input_distance": self.distance_unit, "speed": self.speed_unit,
                          "range": self.range_unit, "output_distance": self.distance_label},
                "warnings": (["Legacy Euclidean units: input dist/speed convention preserved; specify units for physical interpretation."]
                             if self.distance_label == "legacy" else [])
                            + (["Historical maximum_driving_distance has no unit; preserved numerically. Use --range-unit m if it denotes metres."]
                               if self.range_unit == "legacy" else [])}
