"""Three-hub adaptation of frozen upstream25. Only deliveries use containers."""
from copy import copy
from functools import lru_cache
from itertools import permutations
from math import inf


def schedule(d, reuse=True):
    if len(d.hubs)!=3:
        raise ValueError("three hubs required")
    cs=d.containers
    yard,base=d.trailer_depot_id,d.depot_id
    v=d.vehicles['tractor']
    limit=float(d.raw['parameters']['Trailer']['maximum_driving_distance'])
    local={c:x['service_time'] for c,x in cs.items() if x['origin']==x['assigned_hub']}
    jobs=sorted(set(cs)-local.keys())
    options={}
    lengths = (1, 2, 3) if reuse else (1,)
    for ids in (seq for n in lengths for seq in permutations(jobs, n)):
        path=[base,yard]
        visits=set()
        drops={}
        events=[]
        dwell=0.
        for c in ids:
            x=cs[c]
            o,h=x['origin'],x['assigned_hub']
            if o in visits and path[-1]!=o or h in visits:
                break
            if o in d.hubs:
                visits.add(o)
                dwell+=x['service_time']
            visits.add(h)
            if path[-1]!=o:
                path.append(o)
            load_at=len(path)-1
            path.append(h)
            events.append((c,load_at,len(path)-1))
            dwell+=x['service_time']
        else:
            path.extend([yard,base])
            legs=[d.distance('tractor',a,b) for a,b in zip(path,path[1:])]
            km=sum(legs)
            if km>v.max_distance+1e-9 or sum(legs[1:-1])>limit+1e-9:
                continue
            work=0.
            manifest=[]
            for c,i,j in events:
                service=cs[c]['service_time']
                load=sum(legs[:i])/v.speed+work
                work+=2*service
                drops[c]=sum(legs[:j])/v.speed+work
                manifest.append(dict(box=c,load_node=i,unload_node=j,load_at=load,ready=drops[c]))
            cost=v.fixed_cost+v.distance_cost*km+dwell*5/60
            options[ids]=dict(path=path,km=km,trailer_km=sum(legs[1:-1]),dwell=dwell,
                              tasks=manifest,cost=cost,end=km/v.speed+work)
    # A distinct destination visit per transported box, hence at most three per duty.
    @lru_cache(None)
    def match(left):
        if not left:
            return 0.,()
        best=(inf,())
        for ids,route in options.items():
            if left[0] in ids and all(c in left for c in ids):
                cost,rest=match(tuple(c for c in left if c not in ids))
                best=min(best,(cost+route['cost'],(ids,)+rest))
        return best
    total,groups=match(tuple(jobs))
    if total==inf:
        raise ValueError('no valid upstream duty')
    duties=[dict(options[g],tractor=k,trailer=k) for k,g in enumerate(groups)]
    ready=dict(local)
    for duty in duties:
        ready.update({t['box']:t['ready'] for t in duty['tasks']})
    assert set(ready)==set(cs)
    return dict(duties=duties,local=local,ready=ready,total=total,
                time_fee=sum(t['dwell'] for t in duties)*5/60)


def assign(d, hubs):
    view=copy(d)
    view.containers={c:dict(v,assigned_hub=hubs[c]) for c,v in d.containers.items()}
    if set(hubs)!=set(d.containers) or not set(hubs.values())<=set(d.hubs):
        raise ValueError('unknown destination')
    # Memoize only immutable per-instance lookups; hub requirements change on swaps.
    if not hasattr(d, '_mixed_weights'):
        view._mixed_weights = {n:d.weights(n) for n in d.customers}
        view.weights = view._mixed_weights.__getitem__
    req = {n:frozenset(view.containers[view.order_to_container[o.id]]['assigned_hub']
                       for o in orders if o.kind == 'delivery')
           for n,orders in view.node_orders.items()}
    view.required_hubs = req.__getitem__
    view.up=schedule(view)
    return view


def assignment(d):
    return {c:x['assigned_hub'] for c,x in d.containers.items()}
