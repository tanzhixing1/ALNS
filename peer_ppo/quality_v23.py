"""Separate 20-customer quality check with the previous 20% removal arm."""
from bench_v23 import OUT, CASES, SEEDS, ROUNDS, run, digest, check, save
from statistics import mean
import json

if __name__=='__main__':
    rows=[]
    for case,p in CASES.items():
        if not case.startswith('20_'):
            continue
        for seed in SEEDS:
            r=run(p,'no_small',seed,ROUNDS)
            r.update(case=case,variant='quality',sha256=digest(p))
            check(r)
            ref=json.loads((OUT/f'{case}_{seed}_cap.json').read_text())
            assert r['initial_routes']==ref['initial_routes']
            rows.append(r)
            print(case,seed,r['final_ok'],r['final_hubs'],r['final']['objective'],r['seconds'],flush=True)
    assert len(rows)==9
    save(OUT/'quality_20.json',rows)
    print('mean',mean(r['seconds'] for r in rows),mean(r['final']['objective'] for r in rows if r['final_ok']))
