"""Solution structure and deterministic, repeatable constraint evaluation.

Timing is evaluated in route order. Drone recovery delays the carrier before
its next departure; later launches use that updated departure time. Evaluating
an unchanged solution never accumulates waiting time or mutates the instance.
"""

import math
from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import dataclass


@dataclass
class Evaluation:
    objective: float
    transport_cost: float
    waiting_cost: float
    penalty: float
    feasible: bool
    violations: dict

    def to_dict(self):
        return dict(vars(self))


class PDPTWState:
    def __init__(self, data):
        self.data, self.routes = data, []
        self.penalty_missing = 100000.0
        self.penalty_timewindow = 1000.0
        self.penalty_capacity = 1000.0
        self.penalty_max_distance = 1000.0
        self.penalty_drone_mismatch = 10000.0
        self.penalty_wait_tractor = 10.0
        self.penalty_wait_truck = 10.0
        self._next_id = Counter()

    def clone(self):
        state = PDPTWState(self.data)
        state.routes = deepcopy(self.routes)
        state._next_id = self._next_id.copy()
        for key in vars(self):
            if key.startswith("penalty_"):
                setattr(state, key, getattr(self, key))
        return state

    def new_vehicle(self, kind, **kwargs):
        if kind not in self.data.vehicles:
            raise ValueError(f"Unknown vehicle type {kind}")
        route = {"type": kind, "id": self._next_id[kind], "path": [], **kwargs}
        self._next_id[kind] += 1
        if kind == "truck":
            hub = kwargs.get("hub", self.data.hub_id)
            route.update(path=[hub, hub], carried_drones=[], max_drones=self.data.max_drones_per_truck)
        self.routes.append(route)
        if kind == "drone":
            truck = self.truck(route.get("carrier"))
            if truck is not None:
                truck["carried_drones"].append(route["id"])
        return route

    def truck(self, tid):
        return next((r for r in self.routes if r["type"] == "truck" and r["id"] == tid), None)

    def remove_drone(self, drone):
        self.routes.remove(drone)
        truck = self.truck(drone.get("carrier"))
        if truck is not None and drone["id"] in truck["carried_drones"]:
            truck["carried_drones"].remove(drone["id"])

    def served_nodes(self):
        return {n for r in self.routes if r["type"] in {"truck", "drone"}
                for n in r["path"][1:-1] if n in self.data.node_orders}

    def remove_customers(self, nodes, cascade=False):
        """Delete customers and dependent sorties; return every customer to repair.

        Cascade additionally removes the carrier tail after an affected recovery
        point, preserving its final hub. Recheck anchors until the structure is
        stable, so no dependent customer disappears from the repair pool.
        """
        removed = set(nodes)
        changed = True
        while changed:
            changed = False
            for truck in [r for r in self.routes if r["type"] == "truck"]:
                truck["path"] = [n for i, n in enumerate(truck["path"])
                                 if i in {0, len(truck["path"])-1} or n not in removed]
            for drone in list(self.routes):
                if drone["type"] != "drone":
                    continue
                truck = self.truck(drone.get("carrier"))
                invalid = (truck is None or drone.get("launch_node") not in truck["path"]
                           or drone.get("recover_node") not in truck["path"]
                           or bool(set(drone["path"][1:-1]) & removed))
                if invalid:
                    removed.update(drone["path"][1:-1])
                    if cascade and truck is not None and drone.get("recover_node") in truck["path"]:
                        idx = truck["path"].index(drone["recover_node"])
                        removed.update(n for n in truck["path"][idx+1:-1] if n in self.data.node_orders)
                        truck["path"] = truck["path"][:idx+1] + truck["path"][-1:]
                    self.remove_drone(drone)
                    changed = True
        return sorted(removed & set(self.data.customers))

    def prune_empty_trucks(self):
        carriers = {r.get("carrier") for r in self.routes if r["type"] == "drone"}
        self.routes[:] = [r for r in self.routes if r["type"] != "truck"
                          or len(r["path"]) > 2 or r["id"] in carriers]

    @staticmethod
    def anchors(drone, truck):
        """Resolve repeated hub nodes by occurrence, never a single node->time map."""
        path = truck["path"]
        pairs = [(i, j) for i, a in enumerate(path) if a == drone.get("launch_node")
                 for j in range(i+1, len(path)) if path[j] == drone.get("recover_node")]
        return min(pairs, default=None)

    def evaluate(self):
        data = self.data
        violations = defaultdict(list)
        penalty = 0.0
        def fail(kind, detail, amount):
            nonlocal penalty
            violations[kind].append(detail)
            penalty += amount
        for route in self.routes:
            route.update(distance=0.0, waiting_time=0.0, late_time=0.0, energy=0.0,
                         arrival_times=[], departure_times=[], load=0.0, peak_payload=0.0,
                         launch_time=None, recover_time=None)
            if any(n not in data.nodes for n in route["path"]):
                raise ValueError("Route contains an unknown node")
        served = Counter()
        for route in self.routes:
            if route["type"] in {"truck", "drone"}:
                for node in route["path"][1:-1]:
                    for order in data.node_orders.get(node, []):
                        served[order.kind, order.id] += 1
                        if route["type"] == "truck" and order.floor == 1:
                            fail("floor", [order.kind, order.id, route["id"]], self.penalty_drone_mismatch)
            if len(route["path"]) < 2:
                fail("structure", [route["type"], route["id"], "short_path"], self.penalty_missing)
        for key in data.orders:
            count = served[key]
            if count == 0:
                fail("missing_orders", list(key), self.penalty_missing)
            elif count > 1:
                fail("duplicate_orders", [*key, count], self.penalty_missing * (count-1))
        def service(route, node, t):
            # All colocated pickup/delivery orders are served during one visit,
            # individually and sequentially; each time window is checked.
            for order in data.node_orders.get(node, []):
                start = max(t, order.earliest)
                route["waiting_time"] += start-t
                late = max(0.0, start-order.latest)
                route["late_time"] += late
                if late > 1e-9:
                    fail("timewindow", [route["type"], route["id"], order.kind, order.id, late], self.penalty_timewindow*late)
                t = start + order.service
            return t
        def final_checks(route):
            vehicle = data.vehicles[route["type"]]
            over_dist = max(0.0, route["distance"] - vehicle.max_distance)
            if over_dist > 1e-9:
                fail("distance", [route["type"], route["id"], over_dist], self.penalty_max_distance*over_dist)
            over_load = max(0.0, route["load"] - vehicle.capacity)
            if over_load > 1e-9:
                fail("capacity", [route["type"], route["id"], over_load], self.penalty_capacity*over_load)
            if route["type"] == "drone" and route["energy"] > vehicle.battery + 1e-9:
                fail("drone", [route["id"], "battery", route["energy"]], self.penalty_drone_mismatch)
        # Fixed upstream container routes determine product availability at hubs.
        ready, delivered_containers = {}, Counter()
        for route in self.routes:
            if route["type"] != "tractor":
                continue
            cid = route.get("container")
            container = data.containers.get(cid)
            path, t = route["path"], 0.0
            if container is None:
                fail("container", [route["id"], "unknown_container"], self.penalty_missing)
            else:
                expected = [data.depot_id, data.trailer_depot_id, container["origin"],
                            container["assigned_hub"], data.trailer_depot_id, data.depot_id]
                if path != expected:
                    fail("container", [route["id"], "invalid_upstream_path"], self.penalty_missing)
                else:
                    delivered_containers[cid] += 1
                route["load"] = float(container.get("weight", 0))
            for i, node in enumerate(path):
                if i:
                    dist = data.distance("tractor", path[i-1], node)
                    route["distance"] += dist
                    t += dist/data.vehicles["tractor"].speed
                route["arrival_times"].append(t)
                if container is not None and i in {2, 3}:
                    t += container["service_time"]
                route["departure_times"].append(t)
                if container is not None and i == 3 and delivered_containers[cid]:
                    ready[cid] = t
            final_checks(route)
        for cid in data.containers:
            if delivered_containers[cid] != 1:
                fail("container", [cid, "delivery_count", delivered_containers[cid]], self.penalty_missing)
        drones = [r for r in self.routes if r["type"] == "drone"]
        evaluated = set()
        for truck in [r for r in self.routes if r["type"] == "truck"]:
            path = truck["path"]
            if len(path) < 2:
                continue
            hub = path[0]
            if hub not in data.hubs or path[-1] != hub:
                fail("structure", ["truck", truck["id"], "hub_endpoints"], self.penalty_drone_mismatch)
            attached = [r for r in drones if r.get("carrier") == truck["id"]]
            if len(attached) > truck.get("max_drones", data.max_drones_per_truck):
                fail("drone", [truck["id"], "fleet_limit"], self.penalty_drone_mismatch)
            if set(truck.get("carried_drones", [])) != {r["id"] for r in attached}:
                fail("drone", [truck["id"], "carrier_manifest"], self.penalty_drone_mismatch)
            launches, recoveries = defaultdict(list), defaultdict(list)
            valid = []
            for drone in attached:
                pair = self.anchors(drone, truck)
                dpath = drone["path"]
                if (pair is None or len(dpath) < 3 or dpath[0] != drone.get("launch_node")
                        or dpath[-1] != drone.get("recover_node")
                        or any(n not in data.node_orders for n in dpath[1:-1])):
                    fail("drone", [drone["id"], "anchors_or_path"], self.penalty_drone_mismatch)
                    continue
                launches[pair[0]].append(drone)
                recoveries[pair[1]].append(drone)
                valid.append(drone)
            own_nodes = path[1:-1]
            all_nodes = own_nodes + [n for d in valid for n in d["path"][1:-1]]
            containers = set()
            for n in all_nodes:
                if n not in data.node_orders:
                    fail("structure", ["truck", truck["id"], "noncustomer_interior", n], self.penalty_drone_mismatch)
                for order in data.node_orders.get(n, []):
                    cid = data.order_to_container.get(order.id) if order.kind == "delivery" else None
                    if cid is not None:
                        containers.add(cid)
                        if data.containers[cid]["assigned_hub"] != hub:
                            fail("container", [order.id, "wrong_hub", hub], self.penalty_missing)
            t = max((ready.get(cid, 0.0) for cid in containers), default=0.0)
            truck["start_time"] = t
            load = sum(data.weights(n)[0] for n in all_nodes)
            truck["load"] = load
            finish_times = {}
            for i, node in enumerate(path):
                if i:
                    dist = data.distance("truck", path[i-1], node)
                    truck["distance"] += dist
                    t += dist/data.vehicles["truck"].speed
                truck["arrival_times"].append(t)
                recover_at = max((finish_times[d["id"]] for d in recoveries[i]), default=t)
                truck["waiting_time"] += max(0.0, recover_at-t)
                t = max(t, recover_at)
                for drone in recoveries[i]:
                    drone["recover_time"] = t
                    drone["waiting_time"] += max(0.0, t-finish_times[drone["id"]])
                    drone["departure_times"][-1] = t
                    load += sum(data.weights(n)[1] for n in drone["path"][1:-1])
                truck["load"] = max(truck["load"], load)
                if 0 < i < len(path)-1:
                    t = service(truck, node, t)
                    deliver, pickup = data.weights(node)
                    load = load-deliver+pickup
                    truck["load"] = max(truck["load"], load)
                truck["departure_times"].append(t)
                for drone in launches[i]:
                    load -= sum(data.weights(n)[0] for n in drone["path"][1:-1])
                    finish_times[drone["id"]] = self._fly(drone, t, service)
                    evaluated.add(drone["id"])
                    final_checks(drone)
        for drone in drones:
            if drone["id"] not in evaluated:
                fail("drone", [drone["id"], "not_launched"], self.penalty_drone_mismatch)
        for route in self.routes:
            if route["type"] == "truck":
                final_checks(route)
        transport = sum(data.vehicles[r["type"]].fixed_cost + data.vehicles[r["type"]].distance_cost*r["distance"]
                        + (float(data.raw["parameters"].get("Trailer", {}).get("fixed fee", 0)) if r["type"] == "tractor" else 0)
                        for r in self.routes)
        waiting = sum((self.penalty_wait_truck if r["type"] == "truck" else self.penalty_wait_tractor)*r["waiting_time"]
                      for r in self.routes if r["type"] in {"truck", "tractor"})
        return Evaluation(transport+waiting+penalty, transport, waiting, penalty, not violations, dict(violations))

    def _fly(self, drone, start, service):
        data, path = self.data, drone["path"]
        load = sum(data.weights(n)[0] for n in path[1:-1])
        drone["load"] = drone["peak_payload"] = load
        drone["launch_time"] = start
        t = start
        for i, node in enumerate(path):
            if i:
                dist = data.distance("drone", path[i-1], node)
                drone["distance"] += dist
                drone["energy"] += (data.energy_load*load + data.energy_base)*dist
                t += dist/data.vehicles["drone"].speed
            drone["arrival_times"].append(t)
            if 0 < i < len(path)-1:
                t = service(drone, node, t)
                deliver, pickup = data.weights(node)
                load = load-deliver+pickup
                drone["load"] = drone["peak_payload"] = max(drone["load"], load)
            drone["departure_times"].append(t)
        return t

    def objective(self):
        return self.evaluate().objective

    def check_feasibility_full(self):
        e = self.evaluate()
        return e.feasible, e.penalty, e.violations

    def pretty_print(self):
        evaluation = self.evaluate()
        print(f"Objective={evaluation.objective:.4f}; feasible={evaluation.feasible}; penalty={evaluation.penalty:.4f}")
        for route in self.routes:
            print(f"{route['type']}[{route['id']}]: {route['path']} distance={route['distance']:.3f}")
