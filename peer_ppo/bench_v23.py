"""Rotated matched test for the fixed-hub fleet limit. No model training."""
import json
import random
from pathlib import Path
from layer_ablation import CASES,SEEDS,ROUNDS,HERE,save,digest,OUT as OLD
from layer_v23 import run,previous,counts,audit
from verify_layer_v2 import recheck
from combined import PDPTWInstance

OUT=HERE/'fleet_v23'
ARMS=['control','cap','cap_cool']
def check(r):
    case=r['case']
    data=PDPTWInstance(CASES[case])
    assert r['sha256']==digest(CASES[case])
    assert len(r['history'])==r['rounds']==ROUNDS
    for stage in ('initial','final'):
        e=recheck(data,r,stage)
        routes=r[stage+'_routes']
        assert {t['container']:t['path'][3] for t in routes if t['type']=='tractor'}=={c:v['assigned_hub'] for c,v in data.containers.items()}
        r[stage+'_hubs']=[counts(routes)[h] for h in data.hubs]
        r[stage+'_ok']=e.feasible and not audit(routes,3)
        if r['variant']!='control':
            assert not audit(routes,3)
    if r['variant']=='control':
        old=json.loads((OLD/f"{case}_{r['seed']}_no_sa.json").read_text())
        assert old['final_routes']==r['final_routes'] and old['initial_routes']==r['initial_routes']
        assert old['actions']==r['actions']
    return r

def main():
    OUT.mkdir(exist_ok=True)
    blocks=[(c,s) for c in CASES for s in SEEDS]
    random.Random(230).shuffle(blocks)
    jobs=[(c,s,ARMS[(j+i)%3]) for i,(c,s) in enumerate(blocks) for j in range(3)]
    design=dict(jobs=[list(j) for j in jobs],rounds=ROUNDS,limit=3,
                sources={k:digest(HERE/k) for k in ('combined.py','layer_v2.py','layer_v23.py','bench_v23.py')},
                inputs={k:digest(p) for k,p in CASES.items()})
    manifest=OUT/'design.json'
    if manifest.exists():
        assert json.loads(manifest.read_text())==design
    else: save(manifest,design)
    starts={}
    for i,(case,seed,variant) in enumerate(jobs,1):
        dest=OUT/f'{case}_{seed}_{variant}.json'
        if dest.exists():
            r=check(json.loads(dest.read_text()))
        else:
            solver=previous if variant=='control' else run
            r=solver(CASES[case],'full' if variant=='cap_cool' else 'no_sa',seed,ROUNDS,case.startswith('50_'))
            r.update(case=case,variant=variant,sha256=design['inputs'][case])
            check(r)
            save(dest,r)
            print(i,case,seed,variant,r['final_hubs'],r['final_ok'],round(r['final']['objective'],4),round(r['seconds'],2),flush=True)
        assert starts.setdefault((case,variant=='control'),r['initial_routes'])==r['initial_routes']
if __name__=='__main__':
    main()
