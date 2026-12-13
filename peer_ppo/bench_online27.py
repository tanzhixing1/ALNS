from concurrent.futures import ProcessPoolExecutor,as_completed
from cases_mixed import HERE,save,digest
from online_v27 import run
from time import process_time,perf_counter
from statistics import mean

OUT=HERE/'validation_online27'

def one(job):
    n,i,s=job
    src=HERE/('validation_mixed' if n==50 else 'validation_v26_100')/'inputs'/f'{i}.json'
    t=process_time()
    w=perf_counter()
    r=run(src,s,100,3 if n==50 else 4)
    r.update(cpu=process_time()-t,wall=perf_counter()-w,sha=digest(src),job=job)
    save(OUT/f'{n}_{i}_{s}.json',r)
    return [n,i,s,r['initial'],r['final']['objective'] if r['final']['feasible'] else None,r['cpu'],r['wall'],r.get('physical'),r.get('sorties'),sum(bool(x['repeat_sorties']) for x in r['history']),sum(bool(x['chosen']) for x in r['swaps'])]

if __name__=='__main__':
    OUT.mkdir(exist_ok=True)
    rows=[]
    with ProcessPoolExecutor(9) as pool:
        fs=[pool.submit(one,(n,i,s)) for s in (7,14,42) for i in range(4,11) for n in (100,50)]
        for f in as_completed(fs):
            rows.append(f.result())
            print(len(rows),rows[-1],flush=True)
    save(OUT/'summary.json',dict(fields='n case seed initial cost cpu wall physical sorties reuse_rounds swaps',rows=sorted(rows)))
    for n in (50,100):
        ok=[x for x in rows if x[0]==n and x[4]!=None]
        print(n,len(ok),list(map(mean,zip(*ok))),sum(x[8]>x[7] for x in ok),sum(x[4]<x[3]-1e-7 for x in ok))
