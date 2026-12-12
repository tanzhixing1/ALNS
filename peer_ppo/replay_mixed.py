"""Recheck delivery manifests, pickup returns, timing and costs outside search."""
from collections import Counter, defaultdict
from copy import deepcopy

from audit_v25 import close, replay
from combined import PDPTWState
from evaluate25 import evaluate
from layer_v23 import counts


def single_box_cost(d):
    """Counterfactual: one crew per nonlocal delivery container."""
    tractor = d.vehicles['tractor']
    depot, yard = d.depot_id, d.trailer_depot_id
    cost = 0.
    for box in d.containers.values():
        origin, hub = box['origin'], box['assigned_hub']
        if origin == hub:
            continue
        path = [depot, yard, origin, hub, yard, depot]
        km = sum(d.distance('tractor', x, y) for x, y in zip(path, path[1:]))
        dwell = box['service_time'] * (1 + int(origin in d.hubs))
        cost += tractor.fixed_cost + tractor.distance_cost * km + dwell / 12
    return cost


def audit(d, routes, cost):
    """Inputs are the assigned instance, compact routes and feasible objective."""
    replay(d, d.up)
    assert len({(r['type'], r['id']) for r in routes}) == len(routes)
    assert all(r['type'] in ('truck', 'drone') for r in routes)
    assert Counter(n for r in routes for n in r['path'][1:-1]) == Counter(d.customers)
    fleet = counts(routes)
    assert set(fleet) <= set(d.hubs) and max(fleet.values()) <= 3
    st = PDPTWState(d)
    st.routes = deepcopy(routes)
    vans = {r['id']: r for r in st.routes if r['type'] == 'truck'}
    flights = defaultdict(list)
    for r in st.routes:
        if r['type'] == 'drone':
            assert r['carrier'] in vans
            flights[r['carrier']].append(r)
    for key, van in vans.items():
        assert len(flights[key]) <= d.max_drones_per_truck
        van['carried_drones'] = [f['id'] for f in flights[key]]
    e = evaluate(st)
    assert e.feasible and not e.penalty, e.violations
    close(e.objective, cost)

    # Reconstruct masses from individual orders, not the solver's weights().
    delivery, pickup = Counter(), Counter()
    for o in d.orders.values():
        (delivery if o.kind == 'delivery' else pickup)[o.node] += o.weight
    assert Counter(str(oid) for b in d.containers.values() for oid in b['orders']) == Counter(
        o.id for o in d.orders.values() if o.kind == 'delivery')
    by_hub = Counter()
    by_air = mixed = 0
    parts = dict(truck=0., drone=0.)

    def visit(n, t, load):
        for order in d.node_orders[n]:
            t = max(t, order.earliest)
            assert t <= order.latest + 1e-9
            t += order.service
        assert load >= delivery[n] - 1e-9
        return t, load - delivery[n] + pickup[n]

    def finish(route, km, peak):
        vehicle = d.vehicles[route['type']]
        close(peak, route['load'])
        close(km, route['distance'])
        assert peak <= vehicle.capacity + 1e-9 and km <= vehicle.max_distance + 1e-9
        parts[route['type']] += vehicle.fixed_cost + km * vehicle.distance_cost

    def fly(f, t, load):
        close(t, f['launch_time'])
        close(t, f['arrival_times'][0])
        spec = d.vehicles['drone']
        peak, km, energy = load, 0., 0.
        path = f['path']
        for j, (a, b) in enumerate(zip(path, path[1:]), 1):
            leg = d.distance('drone', a, b)
            km += leg
            energy += leg * (d.energy_base + d.energy_load * load)
            t += leg / spec.speed
            close(t, f['arrival_times'][j])
            if j < len(path) - 1:
                t, load = visit(b, t, load)
                close(t, f['departure_times'][j])
                peak = max(peak, load)
        close(energy, f['energy'])
        assert energy <= spec.battery + 1e-9
        close(load, sum(pickup[n] for n in path[1:-1]))
        finish(f, km, peak)
        return t, load

    for key, van in vans.items():
        path = van['path']
        hub = path[0]
        assert hub == path[-1]
        group = [n for r in [van, *flights[key]] for n in r['path'][1:-1]]
        boxes = {d.order_to_container[o.id] for n in group for o in d.node_orders[n]
                 if o.kind == 'delivery'}
        assert all(d.containers[c]['assigned_hub'] == hub for c in boxes)
        t = max((d.up['ready'][c] for c in boxes), default=0.)
        close(t, van['start_time'])
        load = peak = sum(delivery[n] for n in group)
        expected = sum(pickup[n] for n in group)
        mixed += int(load > 0 and expected > 0)
        km = 0.
        takeoff, land = defaultdict(list), defaultdict(list)
        for f in flights[key]:
            # Only the depot may occur twice: launch there at the start,
            # recover there at the end.
            a, b = f['path'][0], f['path'][-1]
            i, j = path.index(a), len(path) - 1 if b == hub else path.index(b)
            assert i < j and (a, b) == (f['launch_node'], f['recover_node'])
            takeoff[i].append((f, j))
        for i, n in enumerate(path):
            if i:
                leg = d.distance('truck', path[i-1], n)
                km += leg
                t += leg / d.vehicles['truck'].speed
            close(t, van['arrival_times'][i])
            if land[i]:
                t = max(t, max(end for end, _, _ in land[i]))
                for _, cargo, f in land[i]:
                    close(t, f['recover_time'])
                    close(t, f['departure_times'][-1])
                    load += cargo
                    by_air += cargo
                peak = max(peak, load)
            if 0 < i < len(path)-1:
                assert not any(o.floor == 1 for o in d.node_orders[n])
                t, load = visit(n, t, load)
                peak = max(peak, load)
            close(t, van['departure_times'][i])
            for f, j in takeoff[i]:
                payload = sum(delivery[x] for x in f['path'][1:-1])
                load -= payload
                assert load >= -1e-9
                end, cargo = fly(f, t, payload)
                land[j].append((end, cargo, f))
        close(load, expected)
        by_hub[hub] += load
        finish(van, km, peak)
    close(sum(by_hub.values()), sum(pickup.values()))
    close(sum(parts.values()) + d.up['total'], cost)
    return dict(cost=cost, up=d.up['total'], local=len(d.up['local']),
                crews=len(d.up['duties']), jobs=sum(len(v['tasks']) for v in d.up['duties']),
                vans=[fleet[h] for h in d.hubs], no_reuse=single_box_cost(d),
                pickup_kg=sum(pickup.values()), delivery_kg=sum(delivery.values()),
                pickup_by_hub=[by_hub[h] for h in d.hubs], pickup_by_drone_kg=by_air,
                mixed_vans=mixed, **parts)
