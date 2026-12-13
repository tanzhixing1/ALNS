from concurrent.futures import ProcessPoolExecutor,as_completed
from cases_mixed import read,save,digest,HERE,SOURCE
import cases_mixed,bench_v26_100,online_v27
from combined import PEER
from unittest.mock import patch
from time import process_time,perf_counter
import sys
OUT=HERE/'validation271'


def src(n,i):
    if i<4:
        return OUT/f'input{n}_{i}.json'
    return HERE/('validation_mixed' if n==50 else 'validation_v26_100')/'inputs'/f'{i}.json'


def prepare():
    for i in range(1,4):
        ref=read(SOURCE/'4.json')
        x=read(PEER/f'data/original/算例/50顾客/complex_vrp_data_50_{i}.json')
        x['nodes']={k:[v/30 for v in xy] for k,xy in x['nodes'].items()}
        for k in ('parameters','max_drones_per_truck','units'):
            x[k]=ref[k]
        with patch.object(cases_mixed,'read',lambda p:x):
            save(src(50,i),cases_mixed.generate(i))
        with patch.object(bench_v26_100,'read',lambda p:ref if p.parent==SOURCE else read(p)):
            save(src(100,i),bench_v26_100.generate(i))


def one(j):
    n,i,s,a=j
    p=src(n,i)
    out=OUT/f'{n}_{i}_{s}_{a}.json'
    if out.exists():
        return
    if a==271:
        import online271 as solver
    else:
        solver=online_v27
    w=perf_counter()
    t=process_time()
    r=solver.run(p,s,100,3 if n==50 else 4)
    r.update(cpu=process_time()-t,wall=perf_counter()-w,sha=digest(p),job=j)
    save(out,r)
    return round(r['cpu'],1),r['final']['feasible']


if __name__=='__main__':
    OUT.mkdir(exist_ok=True)
    if 'extra' in sys.argv:
        prepare()
    with ProcessPoolExecutor(10) as pool:
        for extra in (False,True):
            if extra and 'extra' not in sys.argv: break
            jobs=[(n,i,s,a) for s in (7,14,42) for i in (range(1,4) if extra else range(4,11))
                  for n in (100,50) for a in ([27,271] if extra else [int(sys.argv[1])])]
            fs={pool.submit(one,j):j for j in jobs}
            for f in as_completed(fs):
                print(fs[f],f.result(),flush=True)
