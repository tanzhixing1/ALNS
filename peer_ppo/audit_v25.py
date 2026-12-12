"""Reconstruct and verify V2.5 records, including intermediate accepted swaps."""
from collections import Counter
from copy import deepcopy
from math import isclose
from combined import PDPTWInstance,PDPTWState
from evaluate25 import evaluate
from upstream25 import assignment,assign,schedule
from layer_v23 import counts
from bench_v25 import INPUT, OUT, ARMS, KEYS, path, read, save, design, digest


def close(x,y):
    assert isclose(x,y,abs_tol=1e-7,rel_tol=0),(x,y)


def replay(d,up):
    # Independent event walk: account for empty moves, loading and unloading.
    depot,yard=d.depot_id,d.trailer_depot_id
    ready={k:b['service_time'] for k,b in d.containers.items() if b['origin']==b['assigned_hub']}
    assert up['local']==ready
    duties=up['duties']
    for key in ('tractor','trailer'):
        assert len(set(x[key] for x in duties))==len(duties)
    km=dwell=0.
    for duty in duties:
        seq=duty['path']
        assert seq[:2]==[depot,yard] and seq[-2:]==[yard,depot]
        assert all(seq.count(h)<=1 for h in d.hubs)
        assert duty['tasks']
        dist=t=service=0.
        pos=0
        def follow(idx):
            nonlocal dist,t,pos
            assert pos<=idx<len(seq)
            while pos<idx:
                leg=d.distance('tractor',seq[pos],seq[pos+1])
                dist+=leg
                t+=leg/d.vehicles['tractor'].speed
                pos+=1
        for task in duty['tasks']:
            c=task['box']
            assert c not in ready
            box=d.containers[c]
            a,b=task['load_node'],task['unload_node']
            assert 2<=a<b==a+1<=len(seq)-3
            assert seq[a]==box['origin'] and seq[b]==box['assigned_hub']
            follow(a)
            close(task['load_at'],t)
            t+=box['service_time']
            follow(b)
            t+=box['service_time']
            service+=(1+int(seq[a] in d.hubs))*box['service_time']
            close(task['ready'],t)
            ready[c]=t
        follow(len(seq)-1)
        close(duty['km'],dist)
        close(duty['end'],t)
        close(duty['dwell'],service)
        close(duty['cost'],28.62+.79*dist+service/12)
        assert dist<=d.vehicles['tractor'].max_distance
        trailer=sum(d.distance('tractor',i,j) for i,j in zip(seq[1:-2],seq[2:-1]))
        close(duty['trailer_km'],trailer)
        assert trailer<=d.raw['parameters']['Trailer']['maximum_driving_distance']
        km+=dist
        dwell+=service
    assert set(d.containers)==set(ready)==set(up['ready'])
    for c in ready:
        close(ready[c],up['ready'][c])
    close(up['time_fee'],dwell/12)
    close(up['total'],28.62*len(duties)+.79*km+dwell/12)


def audit(d,routes,cost):
    replay(d,d.up)
    st=PDPTWState(d)
    st.routes=deepcopy(routes)
    assert len(set((r['id'],r['type']) for r in routes))==len(routes)
    assert Counter(n for r in routes for n in r['path'][1:-1])==Counter(d.customers)
    assert max(counts(routes).values())<=3
    for tr in st.routes:
        if tr['type']=='truck':
            tr['carried_drones']=[f['id'] for f in routes if f.get('carrier')==tr['id']]
    e=evaluate(st)
    assert e.feasible and not e.penalty,e.violations
    close(e.objective,cost)
    for tr in st.routes:
        if tr['type']!='truck':
            continue
        customers=[n for f in st.routes if f is tr or f.get('carrier')==tr['id'] for n in f['path'][1:-1]]
        boxes={d.order_to_container[o.id] for n in customers for o in d.node_orders[n]}
        assert all(d.containers[c]['assigned_hub']==tr['path'][0] for c in boxes)
        close(tr['start_time'],max(d.up['ready'][c] for c in boxes))
    parts={k:sum(d.vehicles[k].fixed_cost+d.vehicles[k].distance_cost*r['distance']
                 for r in st.routes if r['type']==k) for k in ('truck','drone')}
    close(sum(parts.values())+d.up['total'],cost)
    return dict(cost=cost,up=d.up['total'],local=len(d.up['local']),crews=len(d.up['duties']),
                jobs=sum(len(v['tasks']) for v in d.up['duties']),vans=[counts(routes)[h] for h in d.hubs],
                no_reuse=schedule(d,False)['total'],**parts)


def validate(job):
    i,s,a=job
    r=read(path(job))
    assert r['job']==list(job) and r['sha']==digest(INPUT/f'{i}.json')
    assert len(r['history'])==r['rounds']==100 and r['config']['seed']==s
    raw=PDPTWInstance(INPUT/f'{i}.json')
    start=assignment(raw)
    initial=audit(assign(raw,start),r['initial_routes'],r['initial'])
    current=start.copy()
    gain=0.
    accepted=0
    for event in r['swaps']:
        t=event['round']
        assert t%15==0 and len(event['tests'])<=2 and a=='V25'
        assert event['from_map']==current
        prev=r['history'][t-2]['best_feasible_objective']
        close(event['before'],min(prev,event['ordinary']) if event['ordinary_ok'] else prev)
        close(event['after'],r['history'][t-1]['best_feasible_objective'])
        feasible=[f['cost'] for test in event['tests'] for f in test['feasible']]
        close(event['after'],min([event['before'],*feasible]))
        if event['chosen']:
            move=event['chosen']
            assert current[move['box']]==move['src']!=move['dst']
            current[move['box']]=move['dst']
            assert current==event['destination']
            audit(assign(raw,current),event['routes'],event['after'])
            accepted+=1
            gain+=event['before']-event['after']
    assert current==r['destination']
    d=assign(raw,current)
    assert d.up==r['upstream']
    assert r['final']['feasible']
    cost=r['final']['objective']
    close(cost,min([r['initial']]+[h['candidate_objective'] for h in r['history'] if h['candidate_feasible']]))
    close(cost,r['history'][-1]['best_feasible_objective'])
    final=audit(d,r['final_routes'],cost)
    close(r['final']['waiting_cost'],d.up['time_fee'])
    return dict(job=job,initial=initial,final=final,cpu=r['cpu'],wall=r['seconds'],
                checks=len(r['swaps']),tested=sum(len(x['tests']) for x in r['swaps']),
                possible=sum(bool(y['feasible']) for x in r['swaps'] for y in x['tests']),
                accepted=accepted,changed=sum(start[c]!=current[c] for c in start),gain=gain,
                cpu_swap=sum(e['cpu'] for e in r['swaps']))
