"""Derived from rl_alns/state.py evaluate: unchanged last-mile checks, scheduled upstream.
Routes in state are vans and drones only. Tractor duties live in the assignment view.
"""
from collections import Counter, defaultdict
from combined import PDPTWState
from rl_alns.state import Evaluation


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
    ready = data.up['ready']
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
    waiting = data.up['time_fee']
    transport = data.up['total'] - waiting + sum(data.vehicles[r['type']].fixed_cost
                + data.vehicles[r['type']].distance_cost*r['distance'] for r in self.routes)
    return Evaluation(transport+waiting+penalty, transport, waiting, penalty, not violations, dict(violations))
