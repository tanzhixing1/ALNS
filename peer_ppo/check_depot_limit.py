"""Separate necessary condition, not part of the solver's feasibility flag."""
from collections import Counter
import json
from layer_ablation import OUT, ARMS, save

records=[]
for p in sorted(OUT.glob('50_*.json')):
    r=json.loads(p.read_text())
    counts=Counter(t['path'][0] for t in r['final_routes'] if t['type']=='truck')
    records.append(dict(case=r['case'], seed=r['seed'], arm=r['arm'], vans_by_hub=dict(counts),
                        within_limit=max(counts.values(),default=0)<=3))
assert len(records)==54
for a in ARMS:
    print(a,sum(r['within_limit'] for r in records if r['arm']==a),'/9')
save(OUT/'hub_limit.json',records)
