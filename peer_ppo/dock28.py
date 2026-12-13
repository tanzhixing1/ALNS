"""Single directed exchange: launch van precedes the receiving van in time replay."""
from collections import defaultdict
from layer_v27 import allocate
from rl_alns.state import Evaluation


def options(st,log):
    # Last trip of one physical unit -> first trip of another, or park aboard.
    d=st.data
    air=d.vehicles['drone']
    first,last={},{}
    for v,k,i,j,f in log:
        first.setdefault((v,k),f)
        last[v,k]=f
    for (v,k),f in last.items():
        p=f['path']
        for b in st.routes:
            if b['type']!='truck' or b['id']==v:
                continue
            w=b['id']
            starts=[g for (u,_),g in first.items() if u==w]
            park=len(starts)<d.max_drones_per_truck
            for pos,n in enumerate(b['path'][1:-1],1):
                delta=d.distance('drone',p[-2],n)-d.distance('drone',p[-2],p[-1])
                if park and delta < -1e-6:
                    yield delta*air.distance_cost,f['id'],w,pos,-1
                for g in starts:
                    q=g['path']
                    end=len(b['path'])-1 if q[-1]==b['path'][0] else b['path'].index(q[-1])
                    if end<=pos:
                        continue
                    diff=delta+d.distance('drone',n,q[1])-d.distance('drone',q[0],q[1])
                    gain=diff*air.distance_cost-air.fixed_cost
                    if gain < -1e-7:
                        yield gain,f['id'],w,pos,g['id']


def replay(st,move):
    """Decode an overlay on ordinary routes. No mutation, no previous timing reused."""
    d=st.data
    log=allocate(st)
    if log is None:
        return
    vans={r['id']:r for r in st.routes if r['type']=='truck'}
    if len(log)+len(vans)!=len(st.routes):
        return
    by_id={f['id']:(v,k,i,j,f) for v,k,i,j,f in log}
    fid,w,pos,gid=move
    if len(by_id)!=len(log) or fid not in by_id or w not in vans:
        return
    v,k,*_=by_id[fid]
    if v==w or not 0<pos<len(vans[w]['path'])-1:
        return
    keys=[(a,b) for a,b,*_ in log]
    if log[len(keys)-1-keys[::-1].index((v,k))][-1]['id']!=fid:
        return
    merged=None
    if gid==-1:
        if len({b for a,b in keys if a==w})>=d.max_drones_per_truck:
            return
    else:
        if gid not in by_id:
            return
        u,h,_,end,_=by_id[gid]
        merged=(u,h)
        if u!=w or end<=pos or log[keys.index(merged)][-1]['id']!=gid:
            return
    launches=defaultdict(list)
    lands=defaultdict(list)
    own={a:r['path'][1:-1] for a,r in vans.items()}
    dock=vans[w]['path'][pos]
    for a,b,i,j,f in log:
        num=f['id']
        dest=a
        path=f['path'].copy()
        if len(path)<3 or path[0]!=vans[a]['path'][i] or path[-1]!=vans[a]['path'][j]:
            return
        if num==fid:
            j,dest,path[-1]=pos,w,dock
        if num==gid:
            i,path[0]=pos,dock
        unit=(v,k) if (a,b)==merged else (a,b)
        launches[a,i].append((num,unit,path,dest,j))
        lands[dest,j].append(num)
        own[a].extend(path[1:-1])
    nodes=[x for pool in own.values() for x in pool]
    if sorted(nodes)!=sorted(d.customers):
        return
    truck,air=d.vehicles['truck'],d.vehicles['drone']
    km=defaultdict(float)
    last={}
    manifest={}
    cost=d.up['total']
    def service(r,n,t):
        for o in d.node_orders[n]:
            t=max(t,o.earliest)
            if t>o.latest+1e-9:
                raise Late
            t+=o.service
        return t
    class Late(Exception):
        pass
    try:
        for a in sorted(vans,key=lambda x:x!=v):
            p=vans[a]['path']
            if p[0] not in d.hubs or p[-1]!=p[0] or any(d.drone_only(n) for n in p[1:-1]):
                return
            if any(d.required_hubs(n)-{p[0]} for n in own[a]):
                return
            t=max((d.up['ready'].get(d.order_to_container.get(o.id),0.) for n in own[a]
                   for o in d.node_orders[n] if o.kind=='delivery'),default=0.)
            load=sum(d.weights(n)[0] for n in own[a])
            distance=0.
            for i,n in enumerate(p):
                if i:
                    leg=d.distance('truck',p[i-1],n)
                    distance+=leg
                    t+=leg/truck.speed
                for num in lands[a,i]:
                    t=max(t,manifest[num]['arrival'])
                    load+=manifest[num]['pickup']
                for num in lands[a,i]:
                    rec=manifest[num]
                    rec['recover']=t
                    last[tuple(rec['unit'])]=(a,t)
                if load>truck.capacity+1e-9:
                    return
                if 0<i<len(p)-1:
                    t=service(None,n,t)
                    drop,pick=d.weights(n)
                    load+=pick-drop
                    if load>truck.capacity+1e-9:
                        return
                for num,unit,path,dest,j in launches[a,i]:
                    if unit in km and (unit not in last or last[unit][0]!=a or last[unit][1]>t+1e-9):
                        return
                    last.pop(unit,None)
                    load-=sum(d.weights(x)[0] for x in path[1:-1])
                    f=dict(path=path,distance=0.,energy=0.,arrival_times=[],departure_times=[])
                    arrival=st._fly(f,t,service)
                    km[unit]+=f['distance']
                    if (km[unit]>air.max_distance+1e-9 or f['energy']>air.battery+1e-9
                            or f['load']>air.capacity+1e-9 or load < -1e-9):
                        return
                    manifest[num]=dict(flight=num,unit=list(unit),van=a,receiver=dest,path=path,
                        start=i,end=j,launch=t,arrival=arrival,km=f['distance'],energy=f['energy'],
                        peak=f['load'],pickup=sum(d.weights(x)[1] for x in path[1:-1]))
            if distance>truck.max_distance+1e-9:
                return
            cost+=truck.fixed_cost+truck.distance_cost*distance
    except Late:
        return
    if len(last)!=len(km) or len(manifest)!=len(log):
        return
    cost+=len(km)*air.fixed_cost+sum(km.values())*air.distance_cost
    fee=d.up['time_fee']
    return Evaluation(cost,cost-fee,fee,0.,True,{}),list(manifest.values()),len(km)
