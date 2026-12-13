"""Same-carrier reuse descent after the unchanged V2.6 search."""
from collections import defaultdict
from combined import PDPTWInstance, PDPTWState
from evaluate25 import evaluate
from layer_v2 import route_key
from layer_v23 import counts
from upstream_mixed import assign
import layer_v26
import time


def allocate(st):
    """Minimum interval coloring per van. Recover at j before launching at j."""
    tasks = defaultdict(list)
    for f in st.routes:
        if f['type'] != 'drone':
            continue
        van = st.truck(f['carrier'])
        pair = st.anchors(f, van) if van else None
        if not pair:
            return None
        tasks[van['id']].append((*pair, f['id'], f))
    log = []
    for van, flights in tasks.items():
        free = []
        for i,j,_,f in sorted(flights):
            slot = next((k for k,end in enumerate(free) if end <= i), len(free))
            if slot == len(free):
                if slot >= st.data.max_drones_per_truck:
                    return None
                free.append(j)
            free[slot] = j
            log.append((van, slot, i, j, f))
    return log


def check(d, routes, limit):
    if max(counts(routes).values(),default=0)>limit:
        return None
    st = PDPTWState(d)
    st.routes = [dict(r) for r in routes]
    if len({(r['type'],r['id']) for r in routes}) != len(routes):
        return None
    log = allocate(st)
    if log is None:
        return None
    for v in st.routes:
        if v['type']=='truck':
            ids = [f['id'] for t,_,_,_,f in log if t==v['id']]
            # evaluate25 counts flight records. Physical limits enforced by allocate.
            v.update(carried_drones=ids,max_drones=len(ids))
    e = evaluate(st)
    if not e.feasible:
        return None
    air = d.vehicles['drone']
    km = defaultdict(float)
    last = {}
    manifest = []
    for v,k,i,j,f in log:
        key = (v,k)
        if last.get(key,0.) > f['launch_time']+1e-9:
            return None
        last[key] = f['recover_time']
        km[key] += f['distance']
        if km[key] > air.max_distance+1e-9:
            return None
        manifest.append(dict(van=v,slot=k,flight=f['id'],start=i,end=j,
                             launch=f['launch_time'],recover=f['recover_time'],
                             energy=f['energy'],peak=f['load'],km=f['distance']))
    discount = (len(log)-len(km))*air.fixed_cost
    e.transport_cost -= discount
    e.objective -= discount
    return dict(final=e.to_dict(), routes=route_key(st), manifest=manifest,
                physical=len(km), sorties=len(log))


def flight(fid,van,a,b,seq):
    return dict(type='drone',id=fid,carrier=van,launch_node=a,recover_node=b,path=[a,*seq,b])


def proposals(routes):
    fid = 1+max((f['id'] for f in routes if f['type']=='drone'),default=-1)
    for vi,v in enumerate(routes):
        if v['type']!='truck':
            continue
        p = v['path']
        vid = v['id']
        flights = [(idx,f) for idx,f in enumerate(routes) if f.get('carrier')==vid]
        if not flights:
            continue
        anchors = {n for _,f in flights for n in (f['path'][0],f['path'][-1])}
        # Replace an unanchored van stop by an additional sortie.
        for i,n in enumerate(p[1:-1],1):
            if n in anchors:
                continue
            trial = routes.copy()
            trial[vi] = dict(v,path=p[:i]+p[i+1:])
            trial.append(flight(fid,vid,p[i-1],p[i+1],[n]))
            yield 'transfer',trial
        for idx,f in flights:
            seq = f['path'][1:-1]
            # Re-anchor one flight adjacent to a second flight, or split it
            # into two sorties with a handoff at a van customer.
            for i,node in enumerate(p[1:-1],1):
                if len(flights)>1 and node in anchors:
                    for a,b in ((f['path'][0],node),(node,f['path'][-1])):
                        trial = routes.copy()
                        trial[idx] = flight(f['id'],vid,a,b,seq)
                        yield 'dock',trial
                for cut in range(1,len(seq)):
                    trial = routes.copy()
                    trial[idx] = flight(f['id'],vid,f['path'][0],node,seq[:cut])
                    trial.append(flight(fid,vid,node,f['path'][-1],seq[cut:]))
                    yield 'split',trial
        # Two simultaneous hub flights may become two sequential flights.
        if len(flights)==2:
            for (a,f),(b,g) in (flights,flights[::-1]):
                for n in p[1:-1]:
                    trial = routes.copy()
                    trial[a] = flight(f['id'],vid,p[0],n,f['path'][1:-1])
                    trial[b] = flight(g['id'],vid,n,p[-1],g['path'][1:-1])
                    yield 'chain',trial


def improve(src, base, passes=3):
    d = assign(PDPTWInstance(src),base['destination'])
    limit = base['hub_limit']
    best = check(d,base['final_routes'],limit)
    if not best or not base['final']['feasible']:
        raise ValueError('requires a feasible V2.6 solution')
    trace = []
    tested = feasible = 0
    for _ in range(passes):
        winner = None
        for kind,routes in proposals(best['routes']):
            tested += 1
            r = check(d,routes,limit)
            if r is None:
                continue
            feasible += 1
            if r['final']['objective'] < best['final']['objective']-1e-7:
                winner,best = kind,r
        if not winner:
            break
        trace.append([winner,best['final']['objective']])
    return dict(best, trace=trace,tested=tested, feasible_trials=feasible,
                variant='V27',destination=base['destination'],upstream=d.up,
                base_cost=base['final']['objective'],base_drones=base['final_fleet'][1])


def run(src,seed=7,rounds=100,limit=3):
    from unittest.mock import patch
    import layer_v23
    start=time.perf_counter()
    native=layer_v23.run
    with patch.object(layer_v23,'run',lambda *a:native(*a,limit=limit)):
        base=layer_v26.run(src,seed,rounds)
    result=improve(src,base)
    result.update(seconds=time.perf_counter()-start,seed=seed,rounds=rounds,hub_limit=limit)
    return result


if __name__=='__main__':
    import argparse
    from cases_mixed import HERE
    p=argparse.ArgumentParser()
    p.add_argument('case',type=int)
    p.add_argument('--size',type=int,choices=(50,100),default=50)
    p.add_argument('--seed',type=int,default=7)
    a=p.parse_args()
    folder='validation_mixed' if a.size==50 else 'validation_v26_100'
    print(run(HERE/folder/'inputs'/f'{a.case}.json',a.seed,limit=3 if a.size==50 else 4))
