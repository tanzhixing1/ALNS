"""Print results only over complete three-way comparisons."""
import json
from pathlib import Path
from statistics import mean

files = (Path(__file__).resolve().parent/'scale52_calibrated').glob('*_*_*_*.json')
groups = {}
for p in files:
    r = json.loads(p.read_text())
    groups.setdefault((r['n'],r['instance'],r['seed']),{})[r['method']]=r
print('Finished runs:',sum(map(len,groups.values())),'/ 180')
print('Customers Method MatchedRuns Rounds Feasible FeasibleRate CommonFeasibleN CommonFeasibleCost MeanSeconds')
for n in (50,100):
    for alg in ('alns','q','ppo'):
        rows=[g[alg] for (size,_,_),g in groups.items() if size==n and len(g)==3]
        costs=[g[alg]['cost'] for (size,_,_),g in groups.items() if size==n and len(g)==3 and all(x['feasible'] for x in g.values())]
        good=sum(r['feasible'] for r in rows)
        print(n,alg,len(rows),sum(r['rounds'] for r in rows),good,good/len(rows) if rows else '-',len(costs),
              round(mean(costs),4) if costs else '-',round(mean(r['seconds'] for r in rows),2) if rows else '-')
