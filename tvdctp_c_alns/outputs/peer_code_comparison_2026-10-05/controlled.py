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
ans={}
for pos in [None,0,12]:
 z=copy.deepcopy(s)
 for q in z.drone_sorties:
  if pos!=None:q.update(launch_position=0,recovery_position=pos)
 cost,b=objective(z,d,cfg,use_result_cache=False)
 print(pos,cost,b['violations'],str(z.timing.keys()))
 ans[str(pos)]=dict(cost=cost,violations=b['violations'],timing=z.timing)
s=z
print(str(z.timing)[:600])
for row in ans.values():
 row['timing']={k:row['timing'][k] for k in ['van_arrival','van_waiting_time','service_start']}
print(ans['12']['cost'],ans['12']['violations'])
assert not ans['12']['violations']
peer={}
for name,D,S in [('old',Old,OS),('new',New,NS)]:
 x=S(D(f));x.routes=copy.deepcopy(p['routes'])
 peer[name]=(x,next(r for r in x.routes if r['type']=='truck'))
 ans[name]=[x.objective(),str(x.check_feasibility_full())]
# Fixed sorties leave at depot, return at terminal. Only ground order varies.
air=set(d.customers)-set(base)
assert all(d.service_times[i]==0 and tuple(d.time_windows[i])==(0,360) for i in d.customers)
def gate(q):
 t=106.34906368895787
 load=sum(d.demands[i] for i in d.customers)
 if load>500:return
 load-=sum(d.demands[i] for i in air)
 dist=0
 for i,j in zip(q,q[1:]):
  km=d.ground_distance_matrix[i,j]
  dist+=km;t+=1.5*km
  if j!=h:
   load+=d.pickup_demands[j]-d.demands[j]
   if t>360 or load>500:return
 return round(1352.8258617504666+.875*(dist-sum(d.ground_distance_matrix[i,j] for i,j in zip(base,base[1:]))),9)
assert sum(d.pickup_demands[i] for i in d.customers)<=500
start_route=base[:]
for i in range(1,len(base)-2):
 q=base[:];q[i],q[i+1]=q[i+1],q[i]
 if gate(q) and gate(q)>gate(start_route):start_route=q
print('start',start_route,gate(start_route))
def run(name,seed):
 rng=random.Random(seed);cur=start_route[:];best=val=gate(cur);weights=[[1.,1.],[1.,1.]]
 log=[];calls=0;elapsed=0;invalid=0
 st=time.perf_counter()
 def score(q):
  nonlocal calls,elapsed,invalid
  common=gate(q)
  if common is None:invalid+=1;return math.inf
  calls+=1
  start=time.perf_counter()
  if name=='ours':
   s.van_route=s.van_routes[v]=q
   for flight in s.drone_sorties:flight['recovery_position']=len(q)-1
   _,parts=objective(s,d,cfg,use_result_cache=False)
   native=parts['truck_cost']+parts['van_cost']+parts['drone_cost']
  elif name in peer:
   x,r=peer[name];r['path']=q;x.objective()
   native=1352.8258617504666+.875*(r['distance']-sum(d.ground_distance_matrix[i,j] for i,j in zip(base,base[1:]))
   )
  else:native=common
  assert abs(native-common)<1e-6
  elapsed+=time.perf_counter()-start
  return round(native,9)
 for it in range(20):
  a,b=[rng.choices([0,1],weights=u)[0] for u in weights]
  pool=rng.sample(cur[1:-1],2) if not a else sorted(cur[1:-1],key=lambda n:sum(d.ground_distance_matrix[n,cur[cur.index(n)+j]] for j in [-1,1])-d.ground_distance_matrix[cur[cur.index(n)-1],cur[cur.index(n)+1]],reverse=True)[:2]
  q=[i for i in cur if i not in pool]
  while pool:
   choices=[]
   for n in pool:
    opts=sorted((score(q[:j]+[n]+q[j:]),j) for j in range(1,len(q)))
    if math.isfinite(opts[0][0]):
     choices.append((opts[0][0]-opts[1][0] if b else 0,opts[0][0],n,opts[0][1]))
   if not choices:break
   _,_,n,j=min(choices);q.insert(j,n);pool.remove(n)
  xval=gate(q) if not pool else math.inf
  ok=xval<=val or rng.random()<math.exp((val-xval)/(1000*.9995**it))
  reward=5 if xval<best else 3 if xval<val else int(ok)
  if ok:cur=q;val=xval;best=min(best,val)
  for u,k in zip(weights,[a,b]):u[k]=.8*u[k]+.2*reward
  log.append([a,b,ok,cur,val,best,calls,invalid])
 return dict(total=time.perf_counter()-st,evaluation=elapsed,trace=log)
runs=[]
import feasibility,os
cold=bool(os.getenv('AB_COLD'))
if cold:feasibility.get_cache=lambda *args:None
for seed in [42,7,14]:
 for rep in range(3):
  names=['old','new','ours','control']
  row={n:run(n,seed) for n in names[rep:]+names[:rep]}
  assert all(x['trace']==row['control']['trace'] for x in row.values())
  runs.append(dict(seed=seed,results=row))
for n in names:
 print(n,*[statistics.median(r['results'][n][k] for r in runs) for k in ['total','evaluation']])
for r in runs[::3]:print(r['seed'],r['results']['control']['trace'][-1])
(HERE/('controlled_cold.json' if cold else 'controlled_search.json')).write_text(json.dumps(dict(A=ans,B=runs,start=start_route,initial=gate(start_route)),default=lambda x:x.item()))
