from audit_probe import *
import inspect,textwrap
from types import SimpleNamespace
mode=sys.argv[1]
seed=int(sys.argv[2])
args=SimpleNamespace(customers=20,iterations=20,seed=seed,name='B_'+mode+'_'+str(seed),instance=str(HERE/'bridge_n20_seed42_energyaligned.json'),algorithm='alns',no_profile=False,distance_unit='auto',speed_unit='auto',range_unit='auto')
sys.path[:0]=[str(REPRO),str(PEER)]
if mode.startswith('peer'):
 from rl_alns import operators as op
 if mode in ('peer_noexisting','peer_searchonly'):
  src=inspect.getsource(op.insertion_options).replace('for drone in attached:', 'for drone in []:')
  if mode=='peer_noexisting':exec(src,vars(op))
  else:
   from rl_alns import search
   def fixed(data):
    state=op.build_initial_solution(data)
    exec(src,vars(op))
    return state
   search.build_initial_solution=fixed
 peer(args)
else:
 import operators as op,alns_solver,dataset_loader
 from config import build_config
 data=dataset_loader.generate_toy_data(build_config(num_customers=20,num_orders=20,num_containers=2,seed=42))
 dataset_loader.generate_toy_data=lambda cfg:data
 # Restrict ordinary repair only, keeping initial construction unchanged.
 original=alns_solver.initial_solution
 def start(*a,**kw):
  result=original(*a,**kw)
  if mode!='full':
   if mode!='multi_same':
    op._extend_drone_customers=lambda customer,*args,**kwargs:[customer]
   for name in ['_best_drone_move_for_customers','_enumerate_feasible_drone_moves_for_customers']:
    src=inspect.getsource(getattr(op,name))
    cond={'adj':'launch_van_id!=recovery_van_id or recovery_pos!=launch_pos+1','same':'launch_van_id!=recovery_van_id','multi_same':'launch_van_id!=recovery_van_id','single':'False'}[mode]
    marker='if int(recovery) in customers:'
    assert src.count(marker)==1
    exec(src.replace(marker,'if '+cond+': continue\n                        '+marker),vars(op))
  return result
 alns_solver.initial_solution=start
 repro(args)
