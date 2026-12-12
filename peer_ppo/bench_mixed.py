"""Paired mixed-demand validation. One scoped solver per worker process."""
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from itertools import product
from cases_mixed import HERE, INPUT, OUT, CASES, prepare, digest, read, save
from combined import PEER
from bench_v24 import SEEDS
from layer_mixed import run

ARMS = ('B', 'V24', 'V25')
KEYS = list(product(CASES, SEEDS))


def path(job):
    return OUT / ('_'.join(map(str, job)) + '.json')


def design():
    blocks = KEYS.copy()
    random.Random(2503).shuffle(blocks)
    files = ('run', 'combined', 'layer_v2', 'layer_v23', 'layer_v24', 'layer_v25', 'evaluate25',
             'upstream25', 'upstream_mixed', 'cases_mixed', 'layer_mixed', 'bench_mixed')
    return dict(jobs=[[i,s,ARMS[(k+t)%3]] for k,(i,s) in enumerate(blocks) for t in range(3)],
                inputs={str(i):prepare(i) for i in CASES},
                code={f:digest(HERE/f'{f}.py') for f in files},
                peer={f:digest(PEER/f'rl_alns/{f}.py') for f in ('state','operators','problem','search')},
                python=sys.version, workers=9, rounds=100, interval=15, shortlist=2,
                pickup='return to carrier home hub only; dual demand served on one visit')


def one(job):
    i, s, arm = job
    dest = path(job)
    src = INPUT / f'{i}.json'
    if dest.exists():
        r = read(dest)
        assert r['sha'] == digest(src) and r['job'] == job and len(r['history']) == 100
        return 'saved'
    tick = time.process_time()
    r = run(src, s, arm)
    r.update(cpu=time.process_time()-tick, job=job, sha=digest(src))
    assert len(r['history']) == r['rounds'] == 100
    save(dest, r)
    return (r['final']['feasible'], round(r['final']['objective'], 3), round(r['cpu'], 2),
            sum(bool(x['chosen']) for x in r['swaps']))


def main():
    INPUT.mkdir(parents=True, exist_ok=True)
    spec = design()
    manifest = OUT / 'design.json'
    if manifest.exists():
        assert read(manifest) == spec
    else:
        save(manifest, spec)
    errors = []
    start = time.perf_counter()
    with ProcessPoolExecutor(spec['workers']) as pool:
        jobs = {pool.submit(one, j):j for j in spec['jobs']}
        for k, f in enumerate(as_completed(jobs), 1):
            try:
                print(k, jobs[f], f.result(), round(time.perf_counter()-start, 1), flush=True)
            except Exception as e:
                print('ERROR', jobs[f], e, e.__cause__, flush=True)
                errors.append(jobs[f])
    if errors:
        raise RuntimeError(errors)


if __name__ == '__main__':
    main()
