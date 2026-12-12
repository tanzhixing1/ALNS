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
out={}
for name,D,S in [('old',Old,OS),('new',New,NS)]:
 s=S(D(f))
 s.routes=copy.deepcopy(p['routes'])
 cost=s.objective()
 out[name]=dict(cost=cost,check=str(s.check_feasibility_full()),parts={k:sum(a+b*r['distance'] for r in s.routes if r['type']==k) for k,a,b in [('tractor',166,1.93),('truck',59,.875),('drone',169,.052)]})
 v=next(r for r in s.routes if r['type']=='truck')
 base=v['path'][:]
 times=[]
 for rep in range(5):
  vals=[]
  t=time.perf_counter()
  for i in range(20):
   route=base[:]
   n=route.pop(1+i%(len(base)-2))
   for j in range(1,len(route)):
    v['path']=route[:j]+[n]+route[j:]
    vals.append(s.objective())
  times.append(time.perf_counter()-t)
 out[name].update(seconds=statistics.median(times),calls=len(vals))
 print(out[name])
from config import build_config
from dataset_loader import generate_toy_data
from feasibility import drone_sortie_energy
cfg=build_config(num_customers=20,num_orders=20,num_containers=2,iterations=20,seed=42)
d=generate_toy_data(cfg)
out['repro_transport_only']={}
for k,a,b in [('tractor',166,1.93),('truck',59,.875),('drone',169,.052)]:
 m=d.drone_distance_matrix if k=='drone' else d.ground_distance_matrix
 out['repro_transport_only'][k]=float(sum(a+b*sum(m[i,j] for i,j in zip(r['path'],r['path'][1:])) for r in p['routes'] if r['type']==k))
out['energy']=[float(drone_sortie_energy(dict(launch=q[0],customers=q[1:-1],recovery=q[-1]),d,cfg)) for r in p['routes'] if r['type']=='drone' for q in [r['path']]]
print(out['repro_transport_only'],out['energy'])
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
cost,b=objective(s,d,cfg,use_result_cache=False)
print(cost,b['violations'])
times=[]
for rep in range(5):
 vals=[]
 start=time.perf_counter()
 for i in range(20):
  route=base[:]
  n=route.pop(1+i%(len(base)-2))
  for j in range(1,len(route)):
   s.van_route=s.van_routes[v]=route[:j]+[n]+route[j:]
   vals.append(objective(s,d,cfg,use_result_cache=False)[0])
 times.append(time.perf_counter()-start)
out['ours']=dict(seconds=statistics.median(times),calls=len(vals),times=times,base=cost,violations=b['violations'])
print(out['ours'])
import feasibility
feasibility.get_cache=lambda *args:None
times=[]
for rep in range(5):
 start=time.perf_counter()
 for i in range(20):
  route=base[:]
  n=route.pop(1+i%(len(base)-2))
  for j in range(1,len(route)):
   s.van_route=s.van_routes[v]=route[:j]+[n]+route[j:]
   objective(s,d,cfg,use_result_cache=False)
 times.append(time.perf_counter()-start)
out['without_timing_cache']=times
print(times)
(HERE/'ab_three.json').write_text(json.dumps(out,indent=2))
