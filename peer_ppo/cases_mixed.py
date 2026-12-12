"""Deterministic three-hub derivatives, never modify the archived cases."""
from collections import Counter
import random
from bench_v24 import HERE, INPUT as SOURCE, CASES, save, digest
from hybrid_v24 import read
from combined import PDPTWInstance

OUT = HERE / 'validation_mixed'
INPUT = OUT / 'inputs'


def generate(i):
    x = read(SOURCE / f'{i}.json')
    rng = random.Random(250300 + i)
    x['description'] = f'Derived mixed case {i}: pickups end at the carrier home hub'
    # Same scale as the other two warehouse locations. Keep port jobs unchanged.
    x['hub_id'].append(55)
    x['nodes']['55'] = [rng.randint(10, 50)/30 for _ in range(2)]
    boxes = list(x['containers'].values())
    for _ in range(2):
        by_origin = Counter(b['origin'] for b in boxes if b['origin'] in (3, 4))
        src = max((3, 4), key=lambda h: (by_origin[h], -h))
        assert by_origin[src] >= 2
        rng.choice([b for b in boxes if b['origin'] == src])['origin'] = 55
    # Seven boxes keep three deliveries, the others four. No empty boxes.
    old = x['orders']['delivery']
    outbound = set()
    small = rng.sample(range(10), 7)
    for k, b in enumerate(boxes):
        b['orders'] = rng.sample(b['orders'], 3 if k in small else 4)
        outbound.update(b['orders'])
    dual = set(rng.sample(sorted(outbound), 16))
    delivery, pickup = {}, {}
    for oid, ref in old.items():
        if oid in outbound:
            delivery[oid] = dict(ref, weight=rng.randint(1, 20))
        if oid not in outbound or oid in dual:
            pid = oid.replace('C_', 'P_')
            p = dict(ref, id=pid, weight=rng.randint(1, 20))
            p['origin'] = p.pop('destination')
            # One visit, one handling time. A dual pickup follows unloading.
            if oid in dual:
                p['service_time'] = 0.
            pickup[pid] = p
    for box in boxes:
        box['weight'] = sum(delivery[k]['weight'] for k in box['orders'])
    x['orders'] = dict(delivery=delivery, pickup=pickup)
    return x


def prepare(i):
    x = generate(i)
    dest = INPUT / f'{i}.json'
    if not dest.exists():
        save(dest, x)
    assert x == read(dest)
    d = PDPTWInstance(dest)
    assert len(d.customers) == 50 and len(d.containers) == 10 and len(d.hubs) == 3
    assert len(d.order_to_container) == 33
    sizes = Counter((a > 0, b > 0) for a, b in map(d.weights, d.customers))
    assert sizes == {(True, False): 17, (False, True): 17, (True, True): 16}
    assert all(1 <= o.weight <= 20 for o in d.orders.values())
    assert all(c['orders'] and 'assigned_hub' not in c for c in x['containers'].values())
    return dict(parent=digest(SOURCE / f'{i}.json'), sha=digest(dest), seed=250300+i,
                origins=[sum(c['origin']==h for c in d.containers.values()) for h in [2,*d.hubs]],
                kg=[sum(v) for v in zip(*map(d.weights, d.customers))])


if __name__ == '__main__':
    INPUT.mkdir(exist_ok=True, parents=True)
    for i in CASES:
        print(i, prepare(i))
