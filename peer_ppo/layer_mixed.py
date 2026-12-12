"""Use the frozen three search policies with a shared three-hub adapter."""
import math
from unittest.mock import patch
import layer_v25
from upstream_mixed import assign, assignment


def moves(st, tried):
    """Rank both destinations per delivery box, retaining V2.5's global top-two budget."""
    d = st.data
    plan = assignment(d)
    for cid, box in d.containers.items():
        src = plan[cid]
        nodes = {d.orders['delivery', str(x)].node for x in box['orders']}
        for dst in d.hubs:
            if dst == src or (cid, dst) in tried:
                continue
            view = assign(d, {**plan, cid: dst})
            score = view.up['total']
            for h in d.hubs:
                pool = [n for n in d.customers if h in view.required_hubs(n)]
                total = sum(d.weights(n)[0] for n in pool)
                air = sum(d.weights(n)[0] for n in pool if d.drone_only(n))
                flights = math.ceil(air/d.vehicles['drone'].capacity)
                vans = max(int(bool(pool)), math.ceil(total/d.vehicles['truck'].capacity),
                           math.ceil(flights/d.max_drones_per_truck))
                score += d.vehicles['truck'].fixed_cost*vans + d.vehicles['drone'].fixed_cost*flights
            score += sum(d.distance('truck', dst, n) - d.distance('truck', src, n)
                         for n in nodes)*d.vehicles['truck'].distance_cost
            yield score, cid, dst, view, nodes


def run(path, seed=7, arm='V25', rounds=100, interval=15):
    with patch.multiple(layer_v25, assign=assign, moves=moves):
        return layer_v25.run(path, seed, arm, rounds, interval)
