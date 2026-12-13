"""Fresh solves only. Each worker runs a single policy at a time."""
from bench271 import src, save, read, digest, HERE, ProcessPoolExecutor, as_completed, process_time, perf_counter
from unittest.mock import patch
import layer_v23, layer_mixed, online271, sys

OUT=HERE/'validation28'
def jobs(arms):
    for i in range(1,11):
        for s in (7,14,42):
            for n in (100,50):
                for a in arms:
                    yield n,i,s,a

def path(j):
    return OUT/('_'.join(map(str,j))+'.json')

def one(j):
    n,i,s,a=j
    p=src(n,i)
    limit=3 if n==50 else 4
    if a=='28':
        import online28
    t,w=process_time(),perf_counter()
    if a=='B':
        native=layer_v23.run
        with patch.object(layer_v23,'run',lambda *args:native(*args,limit=limit)):
            r=layer_mixed.run(p,s,'B',100)
        r['physical']=r['sorties']=r['final_fleet'][1]
    elif a=='271':
        r=online271.run(p,s,100,limit)
    else:
        assert a=='28'
        r=online28.run(p,s,100,limit)
    r.update(cpu=process_time()-t,wall=perf_counter()-w,sha=digest(p),job=j)
    assert len(r['history'])==100
    save(path(j),r)
    return round(r['cpu'],2),r['final']['feasible']

if __name__=='__main__':
    OUT.mkdir(exist_ok=True)
    with ProcessPoolExecutor(10) as pool:
        fs={pool.submit(one,j):j for j in jobs(sys.argv[1:]) if not path(j).exists()}
        for f in as_completed(fs):
            print(fs[f],f.result(),flush=True)
