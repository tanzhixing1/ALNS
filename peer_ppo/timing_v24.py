"""Additional interleaved timing block, independent of frozen primary repetitions."""
import random
import sys
import time
from itertools import product
from hybrid_v24 import plan, read, run as hybrid
from bench_v24 import OUT, INPUT, SEEDS, CASES, ARMS, ROUNDS, validate, digest, save, run, previous


def schedule():
    plan()
    arms=ARMS+['hybrid']
    blocks=list(product(CASES,SEEDS))
    random.Random(241).shuffle(blocks)
    # Balanced first-order carryover for four versions, five complete cycles.
    jobs=[[i,s,arms[(j+k)%4]] for j,(i,s) in enumerate(blocks) for k in [0,1,3,2]]
    spec=dict(jobs=jobs,base=digest(OUT/'hybrid_design.json'),
              runner=digest(OUT.parent/'timing_v24.py'),
              reason='Large between-pass load drift; supplemental four-way paired wall and CPU check. Keep original two passes.')
    manifest=OUT/'timing_design.json'
    if manifest.exists():
        assert read(manifest)==spec
    else:
        save(manifest,spec)
    return jobs


if __name__=='__main__':
    jobs=schedule()
    if '--plan' in sys.argv:
        print('Interleaved block:',len(jobs))
        sys.exit()
    assert all((OUT/f'r2_{i}_{s}_{a}.json').exists() for i,s,a in jobs)
    for j,(i,s,a) in enumerate(jobs,1):
        path=OUT/f'r3_{i}_{s}_{a}.json'
        src=INPUT/f'{i}.json'
        baseline=read(OUT/f'r1_{i}_{s}_{a}.json')
        if path.exists():
            r=read(path)
        else:
            solver=previous if a=='control' else run
            start=time.process_time()
            if a=='hybrid':
                r=hybrid(src,seed=s,rounds=ROUNDS,calibrated=True)
            else:
                r=solver(src,'full' if a=='cap_cool' else 'no_sa',s,ROUNDS,True)
            r.update(cpu_including_load=time.process_time()-start,case=f'50_{i}',index=i,
                     variant=a,repetition=3,sha256=digest(src))
        validate(r)
        assert all(baseline[k]==v for k,v in r.items() if k not in {'repetition','seconds','cpu_including_load'})
        if not path.exists():
            save(path,r)
            print(j,i,s,a,round(r['seconds'],2),flush=True)
