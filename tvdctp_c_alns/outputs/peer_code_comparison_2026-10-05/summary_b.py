import json,pstats
from pathlib import Path
root=Path(__file__).parent
for f in sorted(root.glob('B_*.json')):
 x=json.loads(f.read_text())
 r=x.get('profile',{}).get('repair',{}).get('regret_repair',{})
 print(f.stem,round(x['elapsed_seconds'],3),round(x['objective'],4),x['feasible'],r.get('calls'),r.get('candidate_count'),r.get('feasible_candidate_count'),round(r.get('time_seconds',0),2),x.get('candidate_kinds',''))
for f in root.glob('*.prof'):
 p=pstats.Stats(str(f))
 print(f,p.total_tt)
 for (file,line,n),(cc,nc,tt,ct,_) in p.stats.items():
  if n in ['_score_regret_moves_with_exact_objective_delta','_enumerate_feasible_drone_moves','_deduplicate_regret_moves','compute_timing','cache_signature','check_solution_feasible','objective','_candidate_cost','build_initial_solution','repair','destroy','evaluate','_drone_insert_hard_feasible','_extend_drone_customers','insertion_options']:
   print(n,nc,round(tt,3),round(ct,3))
