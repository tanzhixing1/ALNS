from audit_probe import HERE,PEER,REPRO
import json,sys,time,statistics,copy
sys.path.extend(map(str,[REPRO,PEER,PEER/'archive/original_code']))
from rl_alns.problem import PDPTWInstance as New
from rl_alns.state import PDPTWState as NS
from problem_def import PDPTWInstance as Old
from pdptw_state import PDPTWState as OS
read=lambda n:json.loads((HERE/(n+'.json')).read_text(encoding='utf8'))
from rl_alns.operators import build_initial_solution
from rl_alns.search import roulette
f=str(HERE/'bridge_n20_seed42_energyaligned.json');peer_initial=build_initial_solution(New(f));p={'routes':peer_initial.routes}
f=str(HERE/'bridge_n20_seed42_energyaligned.json')
base=next(r['path'] for r in p['routes'] if r['type']=='truck')
from config import build_config
from dataset_loader import generate_toy_data
from feasibility import drone_sortie_energy
cfg=build_config(num_customers=20,num_orders=20,num_containers=2,iterations=20,seed=42)
d=generate_toy_data(cfg)
import initial_solution as init
from objective import objective
cfg=build_config(num_customers=20,num_orders=20,num_containers=2,iterations=20,seed=42,num_tractors=2,num_trailers=2,drones_per_van=3)
d=generate_toy_data(cfg)
h=base[0]
t,c,th,lh,tr,w=init._build_stage1_drayage(d,cfg,{k:h for k in d.container_assignment})
o,a=init._build_assignments(d,c)
vh=cfg.build_van_home(d.transshipment_nodes)
v=next(k for k in vh if vh[k]==h)
dc=cfg.build_drone_initial_carrier(d.transshipment_nodes)
ids=iter(k for k in dc if dc[k]==v)
s=init.TVDState(port_node=d.port_node,truck_depot_node=d.truck_depot_node,transshipment_nodes=d.transshipment_nodes,selected_transshipment=h,container_origin=d.container_origin,truck_route=tr,van_route=base,tractor_routes=t,tractor_home=th,trailer_home=lh,container_routes=c,van_routes={v:base},van_home=vh,drone_initial_carrier=dc,drone_home_warehouse=cfg.build_drone_home_warehouse(d.transshipment_nodes),order_assignment=o,container_assignment=a,service_mode={n:'van' if n in base else 'drone' for n in d.customers},metadata={'warehouse_ready_time':w})
for r in p['routes']:
 if r['type']=='drone':
  q=r['path']
  s.drone_sorties.append(dict(launch=q[0],customers=q[1:-1],recovery=q[-1],launch_van_id=v,recovery_van_id=v,drone_id=next(ids)))

import itertools,random,math,hashlib
from collections import Counter
from feasibility import check_solution_feasible
from statistics import median
# Two vans based at the same receiving warehouse, second available from start.
vs=[k for k in vh if vh[k]==h][:2]
assert len(vs)==2, vh
initial=(tuple((tuple(base), (h,h))),tuple((0,0,len(base)-1,0,tuple(r['path'][1:-1])) for r in p['routes'][3:]))
# Each physical drone keeps its initial carrier and has one flight as in peer baseline.
airids=[k for k in dc if dc[k]==v][:3]
def native(plan):
 routes,flights=plan
 s.van_routes=dict(zip(vs,map(list,routes)));s.van_route=s.van_routes[v]
 s.service_mode={n:'van' for path in routes for n in path[1:-1]}
 s.drone_sorties=[]
 for did,(launch,i,j,end,ns) in enumerate(flights):
  if not ns:continue
  s.service_mode.update(dict.fromkeys(ns,'drone'))
  s.drone_sorties.append(dict(drone_id=airids[did],launch_van_id=vs[launch],recovery_van_id=vs[end],launch_position=i,recovery_position=j,launch=routes[launch][i],recovery=routes[end][j],customers=list(ns)))
 s.unassigned=[];s.timing={}
 val,br=objective(s,d,cfg,use_result_cache=False)
 return val,br['feasible']
def proposals(plan,n,m,level):
 routes,fl=plan
 # Both selected customers are removed; retain fixed anchors by occurrence.
 rem={n,m}
 if any((routes[l][i] in rem or routes[e][j] in rem) for l,i,j,e,q in fl if q):return
 rr=tuple(tuple(k for k in r if k not in rem) for r in routes)
 ff=tuple((l,i-sum(k in rem for k in routes[l][:i]),j-sum(k in rem for k in routes[e][:j]),e,tuple(k for k in q if k not in rem)) for l,i,j,e,q in fl)
 def insert(rs,fs,k,group=()):
  for a,r in enumerate(rs):
   if not group and not d.is_high_floor[k]:
    for pos in range(1,len(r)):
     rs2=list(rs);rs2[a]=r[:pos]+(k,)+r[pos:]
     yield tuple(rs2),tuple((l,i+int(a==l and i>=pos),j+int(a==e and j>=pos),e,q) for l,i,j,e,q in fs)
  for did,(l,i,j,e,q) in enumerate(fs):
   if q and not group:
    for pos in range(len(q)+1):
     yield rs,fs[:did]+((l,i,j,e,q[:pos]+(k,)+q[pos:]),)+fs[did+1:]
   if q:continue
   for i in range(len(rs[0])-1):
    for e,r in enumerate(rs):
     if e and level<2:continue
     for j in range(i+1,len(r)) if e==0 else range(len(r)):
      if not e and level==0 and j!=i+1:continue
      yield rs,fs[:did]+((0,i,j,e,(k,)+group),)+fs[did+1:]
 # local move keeps the second customer in its original place when possible;
 # two-customer insertion is enabled for the expensive operator.
 for rs,fs in insert(rr,ff,n):
  yield from insert(rs,fs,m)
 if level==2:
  yield from insert(rr,ff,n,(m,))
  yield from insert(rr,ff,m,(n,))
def quick(plan):
 rs,fs=plan
 # exact transport objective, all complete feasible states have zero penalty
 value=656.4528591684782
 for a,r in enumerate(rs):
  if len(r)>2 or any(q and a in (l,e) for l,i,j,e,q in fs):value+=59
  value+=.875*sum(d.ground_distance_matrix[i,j] for i,j in zip(r,r[1:]))
 for l,i,j,e,q in fs:
  if q:
   path=(rs[l][i],)+q+(rs[e][j],)
   value+=169+.052*sum(d.drone_distance_matrix[a,b] for a,b in zip(path,path[1:]))
 return float(value)
def run(seed,mode):
 rng=random.Random(seed);cur=best=initial;cc,ok=native(initial);assert ok
 bc=cc;stale=0;w=[1.,1.];cnt=Counter();trace=[]
 start=time.perf_counter()
 for t in range(20):
  a=roulette(w,rng);n,m=rng.sample(sorted(d.customers),2)
  if a and cur[1]:
   groups=[q for l,i,j,e,q in cur[1] if len(q)>=2]
   if groups:n,m=rng.sample(rng.choice(groups),2)
  level={'adj':0,'same':1,'demand':2 if stale>=4 else 1,'full':2}[mode]
  cnt['wide']+=level==2
  choices=set(proposals(cur,n,m,level));cnt['generated']+=len(choices)
  if level==2:
   cnt['cross_candidates']+=sum(any(q and l!=e for l,i,j,e,q in z[1]) for z in choices)
   cnt['pair_candidates']+=sum(any(q in ((n,m),(m,n)) for l,i,j,e,q in z[1]) for z in choices)
  chosen=None
  for pred,z in sorted((quick(z),z) for z in choices):
   val,ok=native(z);cnt['checks']+=1
   if ok:
    assert abs(val-pred)<1e-6,(val,pred)
    chosen=z;break
  accept=False;gain=False
  if chosen is not None:
   cnt['valid_rounds']+=1
   accept=val<=cc or rng.random()<math.exp((cc-val)/(1000*.9995**t))
   if accept:
    cur=chosen;cc=val
    cnt['accepted_cross_rounds']+=any(q and l!=e for l,i,j,e,q in cur[1])
   if cc<bc-1e-8:best=cur;bc=cc;gain=True
  stale=0 if gain else stale+1
  w[a]=.8*w[a]+.2*(5 if gain else 1 if accept else 0)
  trace.append((level,cc,bc))
 dur=time.perf_counter()-start
 cost,ok=native(best);assert ok and abs(cost-bc)<1e-6
 return dict(seed=seed,mode=mode,rounds=len(trace),cost=cost,feasible=ok,time=dur,counts=cnt,trace=trace,plan=best)
if __name__=='__main__':
 print('initial',native(initial),flush=True)
 rows=[]
 for seed in [42,7,14,21,35,56,77,98]:
  modes=['adj','same','demand','full'];random.Random(seed).shuffle(modes)
  for mode in modes:
   x=run(seed,mode);rows.append(x);print(seed,mode,x['cost'],x['time'],flush=True)
  (HERE/'thesis_four.json').write_text(json.dumps(rows,default=str))
