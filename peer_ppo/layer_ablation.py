"""Paired, counterbalanced short-budget E-Layer experiment."""
import hashlib
import json
import random
import sys
from pathlib import Path
from layer_v2 import ARMS, run
from combined import PEER

HERE=Path(__file__).resolve().parent
OUT=HERE/'ablation_v2'
CASES={f'20_{i}':HERE/f'heldout52_final/instance_{i}.json' for i in (701,702,703)}
CASES.update({f'50_{i}':HERE/f'scale52_calibrated/inputs/complex_vrp_data_50_{i}.json' for i in (1,2,3)})
SEEDS=(7,14,42)
ROUNDS=20


def save(path, data):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,indent=2),encoding='utf8')
    tmp.replace(path)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    OUT.mkdir(exist_ok=True)
    keys=[(k,s) for k in CASES for s in SEEDS]
    random.Random(921).shuffle(keys)
    arms=list(ARMS)
    jobs=[]
    for i,(case,seed) in enumerate(keys):
        shift=i%len(arms)
        jobs.extend([case,seed,a] for a in arms[shift:]+arms[:shift])
    sources=[HERE/f'{k}.py' for k in ('combined','layer_v2','layer_ablation')]
    sources.extend(PEER/f'rl_alns/{k}.py' for k in ('state','operators','search','problem'))
    design=dict(inputs={k:digest(p) for k,p in CASES.items()},code={p.name:digest(p) for p in sources},
                rounds=ROUNDS,python=sys.version,jobs=jobs,arms={a:sorted(v) for a,v in ARMS.items()},
                rule='No loss in final feasibility per size, common paired mean cost <= 1.005 times original per size; minimize summed elapsed.')
    manifest=OUT/'design.json'
    if manifest.exists():
        assert json.loads(manifest.read_text())==design
    else:
        save(manifest,design)
    starts={}
    for j,(case,seed,arm) in enumerate(jobs,1):
        path=OUT/f'{case}_{seed}_{arm}.json'
        if path.exists():
            r=json.loads(path.read_text())
        else:
            r=run(CASES[case],arm,seed,ROUNDS,case.startswith('50_'))
            r.update(case=case,sha256=design['inputs'][case])
            if arm=='original' and case in ('20_701','50_1'):
                old=json.loads((HERE/f'selection_e/run_{case[:2]}_{seed}_layer.json').read_text())
                assert r['actions']==old['actions'] and abs(r['final']['objective']-old['final']['objective'])<1e-7
            save(path,r)
            print(j,case,seed,arm,round(r['seconds'],3),round(r['final']['objective'],5),r['final']['feasible'],flush=True)
        base=(r['initial'],r['initial_routes'])
        assert base==starts.setdefault(case,base)


if __name__=='__main__':
    main()
