"""Matched 100-round V2.5/V2.6 runs. Each pair runs serially on one worker."""
from concurrent.futures import ProcessPoolExecutor, as_completed
from hashlib import sha256
import json
import random
import time
from unittest.mock import patch

import bench_mixed as mixed
from bench_mixed import CASES, HERE, INPUT, KEYS, SEEDS, digest, read, save
import layer_mixed
from layer_v2 import route_key
import layer_v25
from upstream_mixed import assignment

OUT = HERE / 'validation_v26'
ARMS = ('V25', 'V26')


def path(job):
    return OUT / ('_'.join(map(str, job)) + '.json')


def design():
    old = mixed.OUT / 'design.json'
    if not all((INPUT / f'{i}.json').is_file() for i in CASES):
        raise FileNotFoundError('The archived mixed inputs must be present')
    archived = read(old)
    if archived != mixed.design():
        raise ValueError('Archived mixed inputs, runtime or source files changed')
    blocks = KEYS.copy()
    random.Random(2603).shuffle(blocks)
    jobs = [[i, s, a] for n, (i, s) in enumerate(blocks)
            for a in (ARMS if n % 2 == 0 else reversed(ARMS))]
    return dict(jobs=jobs, workers=9, rounds=100, interval=15, shortlist=2,
                base=digest(old), inputs=archived['inputs'], python=archived['python'],
                code={f:digest(HERE/f'{f}.py') for f in ('layer_v26','evaluate26','bench_v26')},
                references={mixed.path(j).name:digest(mixed.path(j)) for j in jobs if j[-1]=='V25'},
                timing='CPU and wall include input, construction, search and identical route snapshots; seconds is solver elapsed')


def measured(src, seed, arm, rounds=100):
    # Capture the actual candidate after any warehouse change, including rejects.
    # The legacy solver injects its three callbacks into native.__globals__.
    import layer_v26
    original = layer_v25.native
    snapshots = []

    def traced(data, algorithm, cfg):
        callbacks = {k:traced.__globals__[k] for k in ('build_initial_solution','destroy','repair')}
        improve = callbacks['repair']

        def observe(st, *args):
            improve(st, *args)
            snapshots.append((route_key(st), assignment(st.data)))

        callbacks['repair'] = observe
        with patch.dict(original.__globals__, callbacks):
            return original(data, algorithm, cfg)

    with patch.object(layer_v25, 'native', traced):
        start = time.perf_counter()
        tick = time.process_time()
        r = (layer_mixed.run(src, seed, 'V25', rounds) if arm == 'V25'
             else layer_v26.run(src, seed, rounds=rounds))
        r['cpu'] = time.process_time() - tick
        r['wall'] = time.perf_counter() - start
    if len(snapshots) != rounds:
        raise RuntimeError(f'Captured {len(snapshots)} candidates, expected {rounds}')
    r['candidate_sha'] = [sha256(json.dumps(x, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
                          for x in snapshots]
    return r


def verify(job, r):
    i, seed, arm = job
    ref = read(mixed.path((i, seed, 'V25')))
    if (r['job'] != list(job) or r['variant'] != arm or ref['job'] != [i, seed, 'V25']
            or r['sha'] != ref['sha'] or r['sha'] != digest(INPUT/f'{i}.json')
            or r['rounds'] != 100 or len(r['candidate_sha']) != 100):
        raise ValueError(f'Invalid record for {job}')
    for field in ('history','config','initial','initial_routes','final','final_routes','destination','upstream'):
        if r[field] != ref[field]:
            raise ValueError(f'{job} differs from archived V2.5: {field}')

    def events(row):
        return [{k:v for k,v in e.items() if k != 'cpu'} for e in row['swaps']]

    if events(r) != events(ref):
        raise ValueError(f'{job} differs from archived V2.5: swaps')


def pair(jobs):
    fingerprints = None
    report = []
    for job in jobs:
        i, seed, arm = job
        dest = path(job)
        saved = dest.exists()
        if saved:
            r = read(dest)
        else:
            src = INPUT / f'{i}.json'
            r = measured(src, seed, arm)
            r.update(job=job, sha=digest(src))
        verify(job, r)
        if fingerprints is not None and fingerprints != r['candidate_sha']:
            n = next(n for n,(a,b) in enumerate(zip(fingerprints,r['candidate_sha']),1) if a != b)
            raise ValueError(f'{job}: different candidate routes/assignments at iteration {n}')
        fingerprints = r['candidate_sha']
        if not saved:
            save(dest, r)
        report.append((arm, round(r['cpu'], 3), round(r['wall'], 3), 'saved' if saved else 'new'))
    return report


def main():
    spec = design()
    OUT.mkdir(exist_ok=True)
    manifest = OUT / 'design.json'
    if manifest.exists():
        if read(manifest) != spec:
            raise ValueError('Design changed; use a fresh output directory')
    else:
        save(manifest, spec)
    jobs = spec['jobs']
    start = time.perf_counter()
    with ProcessPoolExecutor(spec['workers']) as pool:
        tasks = {pool.submit(pair, jobs[n:n+2]):jobs[n][:2] for n in range(0,len(jobs),2)}
        for k, task in enumerate(as_completed(tasks), 1):
            print(k, '/', len(tasks), tasks[task], task.result(), round(time.perf_counter()-start,1), flush=True)


if __name__ == '__main__':
    main()
