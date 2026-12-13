"""Independent event replay from the exported physical manifest."""
from collections import Counter,defaultdict
from audit_v25 import close,replay
from combined import PDPTWInstance,PDPTWState
from upstream_mixed import assign
from layer_v23 import audit
from evaluate25 import evaluate
from layer_v27 import check

def verify(raw,r):
    d=assign(raw,r['destination'])
    replay(d,r['upstream'])
    assert d.up['total']==r['upstream']['total']
    routes=r['final_routes']
    assert not audit(routes,r['hub_limit'])
    assert r['final']['feasible']
    cost=r['final']['objective']
    if r['variant']=='B':
        st=PDPTWState(d)
        st.routes=[dict(t) for t in routes]
        for t in st.routes:
            if t['type']=='truck':
                t['carried_drones']=[f['id'] for f in routes if f.get('carrier')==t['id']]
        e=evaluate(st)
        assert e.feasible
        close(e.objective,cost)
        return 0.
    base=check(d,routes,r['hub_limit'])
    if not r.get('cross'):
        assert base['manifest']==r['manifest']
        close(base['final']['objective'],cost)
        return 0.
    vans={x['id']:x['path'] for x in routes if x['type']=='truck'}
    fs={x['flight']:x for x in r['manifest']}
    assert len(fs)==len(routes)-len(vans)==r['sorties']
    launches,lands=defaultdict(list),defaultdict(list)
    initial=defaultdict(set)
    for f in fs.values():
        a,b=f['van'],f['receiver']
        assert vans[a][f['start']]==f['path'][0] and vans[b][f['end']]==f['path'][-1]
        launches[a,f['start']].append(f)
        lands[b,f['end']].append(f)
        initial[f['unit'][0]].add(tuple(f['unit']))
    fid,w,pos,gid=r['cross']
    cross=fs[fid]
    assert [f for f in fs.values() if f['van']!=f['receiver']]==[cross]
    assert (cross['receiver'],cross['end'])==(w,pos)
    if gid!=-1:
        g=fs[gid]
        assert cross['unit']==g['unit'] and g['van']==w and g['start']==pos
        assert cross['recover']<=g['launch']
    drone,truck=d.vehicles['drone'],d.vehicles['truck']
    assert sum(map(len,initial.values()))==r['physical']
    total=d.up['total']+r['physical']*drone.fixed_cost
    flown=Counter()
    def serve(n,t):
        for order in d.node_orders[n]:
            t=max(t,order.earliest)
            assert t<=order.latest+1e-9
            t+=order.service
        return t
    for a in sorted(vans,key=lambda x:x!=cross['van']):
        p=vans[a]
        onboard=initial[a].copy()
        assert len(onboard)<=d.max_drones_per_truck
        nodes=p[1:-1]+[n for f in fs.values() if f['van']==a for n in f['path'][1:-1]]
        load=sum(d.weights(n)[0] for n in nodes)
        t=max((d.up['ready'][d.order_to_container[o.id]] for n in nodes
               for o in d.node_orders[n] if o.kind=='delivery'),default=0.)
        total+=truck.fixed_cost
        for i,n in enumerate(p):
            if i:
                km=d.distance('truck',p[i-1],n)
                total+=km*truck.distance_cost
                t+=km/truck.speed
            for f in lands[a,i]:
                t=max(t,f['arrival'])
                load+=sum(d.weights(x)[1] for x in f['path'][1:-1])
                assert tuple(f['unit']) not in onboard
                onboard.add(tuple(f['unit']))
            assert len(onboard)<=d.max_drones_per_truck and load<=truck.capacity+1e-9
            for f in lands[a,i]:
                close(f['recover'],t)
            if 0<i<len(p)-1:
                t=serve(n,t)
                drop,pick=d.weights(n)
                load+=pick-drop
                assert load<=truck.capacity+1e-9
            for f in launches[a,i]:
                unit=tuple(f['unit'])
                onboard.remove(unit)
                close(t,f['launch'])
                path=f['path']
                mass=sum(d.weights(x)[0] for x in path[1:-1])
                load-=mass
                assert load>=-1e-9
                clock=t
                energy=distance=0.
                for j,(x,y) in enumerate(zip(path,path[1:])):
                    assert 0<=mass<=drone.capacity
                    km=d.distance('drone',x,y)
                    distance+=km
                    energy+=km*(d.energy_base+mass*d.energy_load)
                    clock+=km/drone.speed
                    if j<len(path)-2:
                        clock=serve(y,clock)
                        drop,pick=d.weights(y)
                        mass+=pick-drop
                close(clock,f['arrival'])
                close(energy,f['energy'])
                close(distance,f['km'])
                total+=distance*drone.distance_cost
                flown[unit]+=distance
                assert energy<=drone.battery+1e-9 and flown[unit]<=drone.max_distance+1e-9
    close(total,cost)
    return base['final']['objective']-cost
