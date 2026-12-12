from audit_probe import HERE,PEER,REPRO
import json,sys,time,statistics,copy
sys.path.extend(map(str,[REPRO,PEER,PEER/'archive/original_code']))
from rl_alns.problem import PDPTWInstance as New
from rl_alns.state import PDPTWState as NS
from problem_def import PDPTWInstance as Old
from pdptw_state import PDPTWState as OS
read=lambda n:json.loads((HERE/(n+'.json')).read_text(encoding='utf8'))
p=read('peer_bridge20_energyaligned_control')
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

import random,math
from rl_alns import operators as op
from collections import Counter
P=New(f)
def convert(x):
 z=copy.deepcopy(s)
 z.van_route=z.van_routes[v]=x.routes[2]['path'][:]
 z.drone_sorties=[]
 z.service_mode={n:'van' for n in z.van_route[1:-1]}
 ids=iter(k for k in dc if dc[k]==v)
 for r in x.routes[3:]:
  q=r['path'];i,j=x.anchors(r,x.routes[2])
  z.drone_sorties.append(dict(launch=q[0],customers=q[1:-1],recovery=q[-1],launch_position=i,recovery_position=j,launch_van_id=v,recovery_van_id=v,drone_id=next(ids)))
  z.service_mode.update(dict.fromkeys(q[1:-1],'drone'))
 z.unassigned=sorted(set(d.customers)-set(z.service_mode))
 return z
def run(seed,existing,backend,oracle):
 rng=random.Random(seed);cnt=Counter();times=Counter()
 x=NS(P);x.routes=copy.deepcopy(p['routes']);x._next_id.update(drone=3,truck=1,tractor=2)
 x.routes[2]['path'][4:6]=reversed(x.routes[2]['path'][4:6])
 best=cur=x.evaluate().transport_cost
 assert objective(convert(x),d,cfg)[1]['feasible']
 weights=[[1.,1.],[1.,1.]];log=[];winner=copy.deepcopy(x)
 start=time.perf_counter()
 for it in range(20):
  a,b=[rng.choices([0,1],weights=u)[0] for u in weights]
  y=copy.deepcopy(x);nodes=sorted(y.served_nodes());n=rng.choice(nodes)
  removed=rng.sample(nodes,2) if not a else sorted(nodes,key=lambda k:d.ground_distance_matrix[n,k])[:2]
  if it%4==0 and y.routes[3:]:
   removed=rng.choice(y.routes[3:])['path'][1:-1]
  # retain other customers of a flight when deleting an interior customer
  for r in list(y.routes[3:]):
   r['path']=[r['path'][0]]+[k for k in r['path'][1:-1] if k not in removed]+[r['path'][-1]]
   if len(r['path'])==2 or set(r['path'][::len(r['path'])-1])&set(removed):
    removed.extend(r['path'][1:-1]);y.remove_drone(r)
  y.routes[2]['path']=[k for k in y.routes[2]['path'] if k not in removed]
  pool=sorted(set(removed));val=math.inf
  while pool:
   choices=[]
   for n in pool:
    opts=[];route=y.routes[2];path=route['path']
    actions=[op.Insertion('truck',n,route['id'],j) for j in range(1,len(path)) if not P.drone_only(n)]
    if len(y.routes)<6:actions.extend(op.Insertion('drone',n,route['id'],launch=i,recover=j) for i,j in zip(path,path[1:]))
    if existing:
     actions.extend(op.Insertion('drone_existing',n,r['id'],j) for r in y.routes[3:] for j in range(1,len(r['path'])))
    for action in actions:
     trial=copy.deepcopy(y);op.apply_insertion(trial,action);cnt[action.kind]+=1
     key=tuple(tuple(r['path']) for r in trial.routes)
     if backend in ('both','peer'):
      t=time.perf_counter();e=trial.evaluate();times['peer']+=time.perf_counter()-t
      cost=e.transport_cost
     if backend in ('both','ours'):
      t=time.perf_counter();z=convert(trial);times['adapter']+=time.perf_counter()-t
      t=time.perf_counter();_,br=objective(z,d,cfg,use_result_cache=False);times['ours']+=time.perf_counter()-t
      cost=sum(br[k+'_cost'] for k in ['truck','van','drone'])
     if backend=='both':
      import operators
      ok=all(operators._is_allowed_partial_repair_violation(msg,z) for msg in br['violations']) and not(set(e.violations)-{'missing_orders'})
      assert key not in oracle or oracle[key]==ok
      oracle[key]=ok
      if ok:assert abs(cost-e.transport_cost)<1e-6
     if not oracle[key]:continue
     cost=round(cost,8)
     opts.append((cost,trial,action.kind))
    opts.sort(key=lambda pair:pair[0])
    if opts:
     choices.append((opts[0][0]-opts[1][0] if b and len(opts)>1 else 0,opts[0][0],n,*opts[0][1:]))
   if not choices:break
   _,val,n,y,kind=min(choices);pool.remove(n);cnt['used_'+kind]+=1
  ok=not pool and (val<=cur or rng.random()<math.exp((cur-val)/(1000*.9995**it)))
  reward=5 if ok and val<best else 3 if ok and val<cur else int(ok)
  if ok:x=y;cur=val
  if cur<best:best=cur;winner=copy.deepcopy(x)
  for u,k in zip(weights,[a,b]):u[k]=.8*u[k]+.2*reward
  log.append([a,b,bool(ok),cur,best])
 elapsed=time.perf_counter()-start
 assert winner.evaluate().feasible and objective(convert(winner),d,cfg)[1]['feasible']
 print(seed,existing,best,cnt,times,flush=True)
 return dict(elapsed=elapsed,backend=backend,seed=seed,existing=existing,best=best,counts=cnt,times=times,trace=log,routes=winner.routes)

allrows=[]
for i in [42,7,14]:
 for k in [False,True]:
  oracle={}
  ref=run(i,k,'both',oracle)
  for backend in ['peer','ours']:
   row=run(i,k,backend,oracle)
   assert row['trace']==ref['trace'] and row['counts']==ref['counts'] and row['routes'][2]['path']==ref['routes'][2]['path']
   allrows.append(row)
  (HERE/'joint_independent.json').write_text(json.dumps(allrows,default=str))
