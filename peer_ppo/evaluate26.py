"""Cost-only insertion scorer for V2.5's closed routes and same-carrier sorties.

All accepted solutions still pass through evaluate25.evaluate. Nothing here
changes a route, vehicle id, ALNS score, penalty coefficient or candidate set.
"""
from collections import Counter
from functools import lru_cache

from combined import op

reference = op._candidate_cost


def _penalties(st):
    return (st.penalty_missing, st.penalty_drone_mismatch, st.penalty_timewindow,
            st.penalty_capacity, st.penalty_max_distance)


class Groups:
    """Per-assignment immutable facts. Never share timings across hub reassignments."""

    def __init__(self, data, prices):
        self.data = data
        self.prices = prices
        self.weights = {n:data.weights(n) for n in data.customers}
        self.orders = {n:tuple(data.node_orders[n]) for n in data.customers}
        self.ready = {}
        self.hub = {}
        for n, orders in self.orders.items():
            boxes = [data.containers[data.order_to_container[o.id]] for o in orders
                     if o.kind == 'delivery' and o.id in data.order_to_container]
            self.hub[n] = tuple(b['assigned_hub'] for b in boxes)
            self.ready[n] = max((data.up['ready'][data.order_to_container[o.id]] for o in orders
                                 if o.kind == 'delivery' and o.id in data.order_to_container), default=0.)
        self.air = data.air_distances
        self.road = data.road_distances
        self.van = data.vehicles['truck']
        self.drone = data.vehicles['drone']
        # Bounded, local to one solve. Arguments contain immutable paths only.
        self.price = lru_cache(maxsize=2048)(self._price)

    def _price(self, path, flights):
        """One carrier's cost components in evaluate25's original evaluation order."""
        missing, mismatch, late, capacity, distance = self.prices
        van, drone = self.van, self.drone
        weights, orders = self.weights, self.orders
        hub = path[0]
        violations = []
        ends = {}
        starts = {}
        charges = [0.] * (1 + len(flights))
        nodes = list(path[1:-1])
        for k, flight in enumerate(flights, 1):
            # Only the hub repeats. A hub launch is first, a hub recovery last.
            if flight[0] not in path or flight[-1] not in path:
                return None
            i = path.index(flight[0])
            j = len(path)-1 if flight[-1] == hub else path.index(flight[-1])
            if i >= j:
                return None
            starts.setdefault(i, []).append((k, j, flight))
            nodes.extend(flight[1:-1])
        ready = self.ready
        t = max((ready[n] for n in nodes), default=0.)
        for n in nodes:
            for h in self.hub[n]:
                if h != hub:
                    violations.append(missing)
        load = peak = sum(weights[n][0] for n in nodes)

        def service(n, time):
            for o in orders[n]:
                if time < o.earliest:
                    time = o.earliest
                delay = time - o.latest
                if delay > 1e-9:
                    violations.append(late * delay)
                time += o.service
            return time

        km = 0.
        for i, n in enumerate(path):
            if i:
                leg = self.road[path[i-1], n]
                km += leg
                t += leg / van.speed
            for _, end, cargo in sorted(ends.get(i, ())):
                t = max(t, end)
                load += cargo
            peak = max(peak, load)
            if 0 < i < len(path)-1:
                t = service(n, t)
                drop, collect = weights[n]
                load = load - drop + collect
                peak = max(peak, load)
            for k, j, flight in starts.get(i, ()):
                payload = high = sum(weights[x][0] for x in flight[1:-1])
                load -= payload
                fly_t, air_km, energy = t, 0., 0.
                for p in range(1, len(flight)):
                    dest = flight[p]
                    leg = self.air[flight[p-1], dest]
                    air_km += leg
                    energy += (self.data.energy_load * payload + self.data.energy_base) * leg
                    fly_t += leg / drone.speed
                    if p < len(flight)-1:
                        fly_t = service(dest, fly_t)
                        drop, collect = weights[dest]
                        payload = payload - drop + collect
                        high = max(high, payload)
                # Recoveries add cargo in stored flight order, not launch order.
                ends.setdefault(j, []).append((k, fly_t, sum(weights[x][1] for x in flight[1:-1])))
                charges[k] = drone.fixed_cost + drone.distance_cost * air_km
                if air_km - drone.max_distance > 1e-9:
                    violations.append(distance * (air_km - drone.max_distance))
                if high - drone.capacity > 1e-9:
                    violations.append(capacity * (high - drone.capacity))
                if energy > drone.battery + 1e-9:
                    violations.append(mismatch)
        charges[0] = van.fixed_cost + van.distance_cost * km
        # Van range/capacity checks occur after all flights on ALL carriers.
        tail = []
        if km - van.max_distance > 1e-9:
            tail.append(distance * (km - van.max_distance))
        if peak - van.capacity > 1e-9:
            tail.append(capacity * (peak - van.capacity))
        return tuple(charges), tuple(violations), tuple(tail)

def _signature(st):
    return tuple((r['type'], r['id'], tuple(r['path']), r.get('carrier'),
                  r.get('launch_node'), r.get('recover_node'),
                  tuple(r.get('carried_drones', ())), r.get('max_drones')) for r in st.routes)


class Board:
    """Reuse unchanged vehicle/flight groups for every insertion at a partial solution."""

    def __init__(self, groups, signature):
        self.groups = groups
        self.signature = signature
        self.slots = {}
        self.paths = {}
        self.drones = {}
        self.parts = {}
        self.costs = [0.] * len(signature)
        self.ok = False
        self.nodes = set()
        self.missing = len(groups.data.orders)
        self.floors = 0
        flights = {}
        for pos, (kind, rid, path, parent, a, b, ids, limit) in enumerate(signature):
            if len(path) < 2:
                return
            if kind == 'truck':
                if path[0] != path[-1] or path[0] not in groups.data.hubs or rid in self.paths:
                    return
                self.paths[rid] = path
                self.slots[rid] = [pos]
            elif kind == 'drone':
                if len(path) < 3 or path[0] != a or path[-1] != b or rid in self.drones:
                    return
                attached = flights.setdefault(parent, [])
                self.drones[rid] = (parent, len(attached))
                attached.append((pos, rid, path))
            else:
                return
            for node in path[1:-1]:
                if node in self.nodes or node not in groups.orders:
                    return
                self.nodes.add(node)
                orders = groups.orders[node]
                self.missing -= len(orders)
                if kind == 'truck':
                    self.floors += sum(o.floor == 1 for o in orders)
        if not flights.keys() <= self.paths.keys():
            return
        self.flights = {}
        for rid, path in self.paths.items():
            slots = self.slots[rid]
            attached = flights.get(rid, [])
            ids, limit = signature[slots[0]][-2:]
            if (len(attached) > (groups.data.max_drones_per_truck if limit is None else limit)
                    or set(ids) != {f[1] for f in attached}):
                return
            self.flights[rid] = tuple(f[2] for f in attached)
            slots.extend(f[0] for f in attached)
            part = groups.price(path, self.flights[rid])
            if part is None:
                return
            self.parts[rid] = part
            for pos, cost in zip(slots, part[0]):
                self.costs[pos] = cost
        self.ok = True

    def candidate(self, a):
        n = a.node
        g = self.groups
        if not self.ok or n in self.nodes or n not in g.orders:
            return None
        new = a.kind in ('new_truck', 'new_carrier')
        if new:
            if a.hub not in g.data.hubs:
                return None
            rid = None
            path = (a.hub, n, a.hub) if a.kind == 'new_truck' else (a.hub, a.hub)
            flights = () if a.kind == 'new_truck' else ((a.launch, n, a.recover),)
            if flights and not g.data.max_drones_per_truck:
                return None
        else:
            rid = a.route_id
            if a.kind == 'drone_existing':
                rid, idx = self.drones[rid]
            path, flights = self.paths[rid], self.flights[rid]
            if a.kind == 'truck':
                path = path[:a.position] + (n,) + path[a.position:]
            elif a.kind == 'drone_existing':
                f = flights[idx]
                f = f[:a.position] + (n,) + f[a.position:]
                flights = flights[:idx] + (f,) + flights[idx+1:]
            elif a.kind == 'drone':
                limit = self.signature[self.slots[rid][0]][-1]
                if len(flights) >= (g.data.max_drones_per_truck if limit is None else limit):
                    return None
                flights += ((a.launch, n, a.recover),)
            else:
                return None
        part = g.price(path, flights)
        if part is None:
            return None
        costs = self.costs.copy()
        if new:
            costs.extend(part[0])
        else:
            for pos, cost in zip(self.slots[rid], part[0]):
                costs[pos] = cost
            if a.kind == 'drone':
                costs.append(part[0][-1])
        # Preserve original summation order, including infeasible partial repairs.
        missing, mismatch = g.prices[:2]
        floors = self.floors
        if a.kind in ('truck', 'new_truck'):
            floors += sum(o.floor == 1 for o in g.orders[n])
        penalty = floors * mismatch + (self.missing - len(g.orders[n])) * missing
        for phase in (1, 2):
            for key, old in self.parts.items():
                for amount in (part if key == rid else old)[phase]:
                    penalty += amount
            if new:
                for amount in part[phase]:
                    penalty += amount
        up = g.data.up
        fee = up['time_fee']
        return (up['total'] - fee + sum(costs)) + fee + penalty

class Scorer:
    """Per-run state only. Stale boards cannot follow an in-place path edit."""

    def __init__(self, verify=False):
        self.groups = self.board = None
        self.verify = verify
        self.stats = Counter()

    def score(self, st, action):
        self.stats['scores'] += 1
        prices = _penalties(st)
        if self.groups is None or st.data is not self.groups.data or prices != self.groups.prices:
            if self.groups is not None:
                self.groups.price.cache_clear()
            self.groups = Groups(st.data, prices)
            self.board = None
            self.stats['views'] += 1
        key = _signature(st)
        if self.board is None or key != self.board.signature:
            self.board = Board(self.groups, key)
            self.stats['boards'] += 1
        cost = self.board.candidate(action)
        if cost is None:
            self.stats['fallback'] += 1
            return reference(st, action)
        if self.verify:
            original = reference(st, action)
            if cost != original:
                raise AssertionError((action, cost, original, key))
        return cost
