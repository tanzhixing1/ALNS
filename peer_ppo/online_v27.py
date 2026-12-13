"""Online V2.7: score physical slots in every V2.6 insertion and ALNS step."""
from unittest.mock import patch
from collections import defaultdict
from layer_v27 import flight
import layer_v23
import layer_v25
import layer_v26
from evaluate26 import Groups, Board
from layer_v27 import allocate, check, evaluate, PDPTWState, assign, PDPTWInstance

base_price = Groups._price


def chain(st):
    """Try one same-carrier handoff before SA and best-solution updates."""
    base=online_eval(st)
    if not base.feasible:
        return
    best=base.objective
    winner=None
    for v in st.routes:
        if v['type']!='truck' or len(v['path'])<3:
            continue
        p=v['path']
        fs=[f for f in st.routes if f.get('carrier')==v['id']]
        if len(fs)!=2:
            continue
        for f,g in (fs,fs[::-1]):
            for n in p[1:-1]:
                a,b=f['path'],g['path']
                f.update(flight(f['id'],v['id'],p[0],n,a[1:-1]))
                g.update(flight(g['id'],v['id'],n,p[-1],b[1:-1]))
                e=online_eval(st)
                if e.feasible and e.objective<best-1e-7:
                    best,winner=e.objective,st.clone()
                f.update(flight(f['id'],v['id'],a[0],a[-1],a[1:-1]))
                g.update(flight(g['id'],v['id'],b[0],b[-1],b[1:-1]))
    if winner:
        st.routes=winner.routes


def price(self, path, flights):
    if not flights:
        return base_price(self,path,flights)
    spans = []
    for idx,f in enumerate(flights,1):
        i = path.index(f[0])
        j = len(path)-1 if f[-1]==path[0] else path.index(f[-1])
        spans.append((i,j,idx))
    slots = []
    reused = []
    for i,j,idx in sorted(spans):
        for k,end in enumerate(slots):
            if end<=i:
                slots[k]=j
                reused.append(idx)
                break
        else:
            if len(slots)>=self.data.max_drones_per_truck:
                return None
            slots.append(j)
    result=base_price(self,path,flights)
    if not reused or result is None:
        return result
    charges,issues,tail=result
    charges=list(charges)
    for idx in reused:
        charges[idx]-=self.drone.fixed_cost
    return tuple(charges),issues,tail


def online_eval(st):
    e=evaluate(st)
    log=allocate(st)
    if log is None:
        e.feasible=False
        e.violations['physical']=['overlapping sorties']
        e.penalty+=st.penalty_missing
        e.objective+=st.penalty_missing
        return e
    km=defaultdict(float)
    repeat=set()
    air=st.data.vehicles['drone']
    for v,k,_,_,f in log:
        if (v,k) in km:
            repeat.add(f['id'])
        km[v,k]+=f['distance']
    if any(x>air.max_distance+1e-9 for x in km.values()):
        e.feasible=False
        e.violations['air_range']=['aggregate']
        e.penalty+=st.penalty_missing
    d=st.data
    def cost(r):
        spec=d.vehicles[r['type']]
        x=spec.fixed_cost+spec.distance_cost*r['distance']
        return x-air.fixed_cost if r['type']=='drone' and r['id'] in repeat else x
    e.transport_cost=d.up['total']-e.waiting_cost+sum(map(cost,st.routes))
    e.objective=e.transport_cost+e.waiting_cost+e.penalty
    return e


def run(src,seed=7,rounds=100,limit=3):
    original=PDPTWState.new_vehicle
    native=layer_v23.run
    solve=layer_v25.native
    trace=[]
    candidate=Board.candidate
    def valid_insert(board,a):
        if board.ok and a.kind=='drone':
            path=board.paths[a.route_id]
            start=path.index(a.launch)
            end=len(path)-1 if a.recover==path[0] else path.index(a.recover)
            used=[0]*len(path)
            for f in board.flights[a.route_id]:
                i=path.index(f[0])
                j=len(path)-1 if f[-1]==path[0] else path.index(f[-1])
                for pos in range(max(start,i),min(end,j)):
                    used[pos]+=1
                    if used[pos]>=board.groups.data.max_drones_per_truck:
                        return float('inf')
        return candidate(board,a)
    def create(st,kind,**kw):
        v=original(st,kind,**kw)
        if kind=='truck':
            # Legacy field gates number of sortie records, not physical airframes.
            v['max_drones']=len(st.data.customers) if st.data.max_drones_per_truck else 0
        return v

    def traced(data,algorithm,cfg):
        callbacks={k:traced.__globals__[k] for k in ('build_initial_solution','destroy','repair')}
        fix=callbacks['repair']
        def record(st,*args):
            fix(st,*args)
            log=allocate(st)
            trace.append(None if log is None else len(log)-len({x[:2] for x in log}))
        callbacks['repair']=record
        with patch.dict(solve.__globals__,callbacks):
            return solve(data,algorithm,cfg)

    original_repair=layer_v23.previous.__globals__['local_repair']
    def local(st,*args):
        original_repair(st,*args)
        chain(st)
    with (patch.dict(layer_v23.previous.__globals__,local_repair=local),
          patch.object(layer_v25,'native',traced),
          patch.object(layer_v25,'evaluate',online_eval),
          patch.object(Groups,'_price',price),
          patch.object(Board,'candidate',valid_insert),
          patch.object(PDPTWState,'new_vehicle',create),
          patch.object(layer_v23,'run',lambda *a:native(*a,limit=limit))):
        r=layer_v26.run(src,seed,rounds)
    assert len(trace)==rounds
    for h,n in zip(r['history'],trace):
        h['repeat_sorties']=n
    r.update(variant='V27_online')
    if r['final']['feasible']:
        d=assign(PDPTWInstance(src),r['destination'])
        validated=check(d,r['final_routes'],limit)
        assert validated and abs(validated['final']['objective']-r['final']['objective'])<1e-7
        for key in ('physical','sorties','manifest'):
            r[key]=validated[key]
    return r
