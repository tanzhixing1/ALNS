from audit_probe import *
import functools,runpy
from collections import defaultdict
sys.path[:0]=[str(REPRO),str(PEER)]
layers=defaultdict(float);stack=[]
def watch(mod,n,group):
 old=getattr(mod,n)
 @functools.wraps(old)
 def run(*a,**kw):
  t=time.perf_counter();stack.append([group,0])
  try:return old(*a,**kw)
  finally:
   dt=time.perf_counter()-t;_,child=stack.pop()
   layers[group]+=dt-child
   if stack:stack[-1][1]+=dt
 setattr(mod,n,run)
mode=sys.argv[1]
if mode=='repro':
 import operators as op,alns_solver as al,evaluation_context as ec
 for n,g in [('_enumerate_feasible_drone_moves','Regret generate drone'),('_enumerate_feasible_van_moves','Regret generate ground'),('_score_regret_moves_with_exact_objective_delta','Regret exact other'),('_deduplicate_regret_moves','Regret dedup'),('evaluate_candidate_objective','candidate exact evaluation'),('regret_repair','Regret other'),('best_mode_repair','global'),('greedy_van_repair','local'),('cascade_repair','cascade')]:
  watch(op,n,g)
  if hasattr(al,n):setattr(al,n,getattr(op,n))
 watch(al,'initial_solution','initial')
 watch(op.TVDState,'copy_for_regret_candidate','regret copy')
else:
 from rl_alns import search,operators as op
 from rl_alns.state import PDPTWState
 for n,g in [('repair','repair other'),('insertion_options','candidate generation'),('_candidate_cost','apply rollback'),('build_initial_solution','initial other'),('destroy','destroy other')]:
  watch(op,n,g)
  if hasattr(search,n):setattr(search,n,getattr(op,n))
 watch(PDPTWState,'evaluate','evaluate')
sys.argv=[str(HERE/'audit_probe.py'),mode,'--seed','42','--iterations','20','--name','exclusive_'+mode,'--instance',str(HERE/'bridge_n20_seed42_energyaligned.json'),'--no-profile']
runpy.run_path(sys.argv[0],run_name='__main__')
(HERE/('exclusive_time_'+mode+'.json')).write_text(json.dumps(layers,indent=2))
