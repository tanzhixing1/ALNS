"""Frozen 100-round paired diagnostic: same seed, only roulette input differs."""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from itertools import product
import random
import time
from unittest.mock import patch
from bench_v24 import INPUT, CASES, SEEDS, HERE, OUT as OLD, save, digest, run, recheck
from hybrid_v24 import read, plan, run as hybrid
from combined import PDPTWInstance, solve
from layer_v23 import counts

OUT=HERE/'adaptive100'
ARMS=('D','B','V24')
POLICIES=('adaptive','uniform')


def jobpath(job):
    i,s,a,p=job
    return OUT/f'{i}_{s}_{a}_{p}.json'


def check(r):
    i,s,a,p=r['job']
    data=PDPTWInstance(INPUT/f'{i}.json')
    assert r['rounds']==len(r['history'])==100 and r['config']['segment_length']==50
    assert r['config']['seed']==s and r['config']['max_no_improve']==0
    assert r['initial_routes']==read(OLD/f'r1_{i}_{s}_cap.json')['initial_routes']
    for stage in ('initial','final'):
        e=recheck(data,r,stage)
        assert e.feasible and not e.penalty
        routes=r[stage+'_routes']
        assert max(counts(routes).values())<=3
        assert {t['container']:t['path'][3] for t in routes if t['type']=='tractor'}=={c:v['assigned_hub'] for c,v in data.containers.items()}
    assert abs(min([r['initial']]+[h['candidate_objective'] for h in r['history'] if h['candidate_feasible']])-r['final']['objective'])<1e-7
    assert r['history'][-1]['best_feasible_objective']==r['final']['objective']


def one(job):
    i,s,a,p=job
    path=jobpath(job)
    if path.exists():
        r=read(path)
        check(r)
        return job,'saved'
    native=solve.__globals__['roulette']
    draws=[]
    ticks={}
    def observe(w,rng):
        n=len(draws)
        if n in (0,40,100):
            ticks[str(n//2)]=time.process_time()-t
        draws.append(list(w))
        return native(w if p=='adaptive' else [1.]*4,rng)
    src=INPUT/f'{i}.json'
    with patch.dict(solve.__globals__,roulette=observe):
        t=time.process_time()
        r=hybrid(src,s,100,True) if a=='V24' else run(src,'full' if a=='B' else 'no_sa',s,100,True)
        ticks['100']=time.process_time()-t
    assert len(draws)==200 and all(w==[1.]*4 for w in draws[:100])
    assert draws[100:]==draws[100:102]*50
    r.update(job=list(job),case=f'50_{i}',weights_at_51=draws[100:102],cpu=ticks)
    check(r)
    save(path,r)
    return job,round(ticks['100'],2)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--workers',type=int,default=10)
    args=parser.parse_args()
    plan()
    OUT.mkdir(exist_ok=True)
    blocks=list(product(CASES,SEEDS,ARMS))
    random.Random(251).shuffle(blocks)
    jobs=[(*k,p) for j,k in enumerate(blocks) for p in POLICIES[::(-1 if j%2 else 1)]]
    spec=dict(jobs=[list(j) for j in jobs],base=digest(OLD/'hybrid_design.json'),
              runner=digest(HERE/'adaptive100.py'),rounds=100,workers=args.workers,
              policy='uniform ignores updated weights at draw time; compare best feasible cost with 1e-7 tolerance')
    manifest=OUT/'design.json'
    if manifest.exists():
        assert read(manifest)==spec
    else:
        save(manifest,spec)
    with ProcessPoolExecutor(args.workers) as pool:
        futures={pool.submit(one,j):j for j in jobs}
        errors=[]
        for n,f in enumerate(as_completed(futures),1):
            try:
                print(n,*f.result(),flush=True)
            except Exception as exc:
                errors.append((futures[f],repr(exc)))
                print('ERROR',errors[-1],exc.__cause__,flush=True)
        if errors:
            raise RuntimeError(errors)
    for k in blocks:
        x,y=[read(jobpath((*k,p))) for p in POLICIES]
        assert x['history'][:50]==y['history'][:50] and x['weights_at_51']==y['weights_at_51']
    print('verified',len(blocks),'paired prefixes')


if __name__=='__main__':
    main()
