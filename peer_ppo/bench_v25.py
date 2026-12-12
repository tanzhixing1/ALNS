"""Matched comparison: common fleet accounting. Disjoint processes only."""
import random
import time
from itertools import product
from concurrent.futures import ProcessPoolExecutor,as_completed
from adaptive100 import HERE, CASES, SEEDS, INPUT, read, save, digest, plan
from layer_v25 import run

OUT=HERE/'validation_v25'
ARMS=('B','V24','V25')
KEYS=list(product(CASES,SEEDS))


def path(job):
    return OUT/('_'.join(map(str,job))+'.json')


def one(job):
    i,s,a=job
    if path(job).exists():
        assert read(path(job))['job']==list(job)
        return 'saved'
    src=INPUT/f'{i}.json'
    tick=time.process_time()
    r=run(src,s,a)
    r.update(cpu=time.process_time()-tick,job=list(job),sha=digest(src))
    assert len(r['history'])==r['rounds']==100
    save(path(job),r)
    return (r['final']['feasible'],round(r['cpu'],2),sum(bool(x['chosen']) for x in r['swaps']))


def design():
    plan()
    blocks=KEYS.copy()
    random.Random(250).shuffle(blocks)
    jobs=[(i,s,ARMS[(j+t)%3]) for j,(i,s) in enumerate(blocks) for t in range(3)]
    return dict(jobs=list(map(list,jobs)),base=digest(HERE/'validation_v24/hybrid_design.json'),
                sources={x:digest(HERE/x) for x in ['layer_v25.py','evaluate25.py','upstream25.py','bench_v25.py']},
                workers=9,rounds=100,interval=15,shortlist=2)


if __name__=='__main__':
    OUT.mkdir(exist_ok=True)
    spec=design()
    p=OUT/'design.json'
    if p.exists():
        assert read(p)==spec
    else:
        save(p,spec)
    errors=[]
    with ProcessPoolExecutor(spec['workers']) as pool:
        fs={pool.submit(one,j):j for j in spec['jobs']}
        for k,f in enumerate(as_completed(fs),1):
            try:
                print(k,fs[f],f.result(),flush=True)
            except Exception as e:
                print('error',fs[f],e,e.__cause__,flush=True)
                errors.append(fs[f])
    assert not errors,errors
