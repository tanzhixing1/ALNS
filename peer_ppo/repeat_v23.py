"""Repeat the complete 50-3 block in reverse arm order; keep primary data intact."""
from bench_v23 import OUT,CASES,ROUNDS,SEEDS,previous,run,save
import json
import time

if __name__=='__main__':
    jobs=json.loads((OUT/'design.json').read_text())['jobs']
    rows=[]
    for case,s,a in reversed(jobs):
        if case!='50_3':
            continue
        prior=json.loads((OUT/f'{case}_{s}_{a}.json').read_text())
        solver=previous if a=='control' else run
        t=time.process_time()
        r=solver(CASES[case],prior['arm'],s,ROUNDS,True)
        cpu=time.process_time()-t
        assert r['final_routes']==prior['final_routes'] and r['history']==prior['history']
        rows.append(dict(variant=a,seed=s,original=prior['seconds'],repeat=r['seconds'],cpu=cpu))
        print(rows[-1],flush=True)
    assert len(rows)==9
    save(OUT/'repeat_50_3.json',rows)
