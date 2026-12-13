"""Counterbalanced adjacent pairs. Independent initial construction every time."""
import bench28 as b
from concurrent.futures import ProcessPoolExecutor,as_completed
OUT=b.OUT/'matched'

def pair(job):
    n,i,s,reverse=job
    b.OUT=OUT
    result=[]
    for a in (['28','271'] if reverse else ['271','28']):
        j=n,i,s,a
        if not b.path(j).exists():
            result.append(b.one(j))
    return result

if __name__=='__main__':
    OUT.mkdir(exist_ok=True)
    with ProcessPoolExecutor(5) as pool:
        fs={pool.submit(pair,(n,i,s,k//2%2)):j for k,j in enumerate(b.jobs(['28'])) for n,i,s,_ in [j]}
        for f in as_completed(fs):
            print(fs[f],f.result(),flush=True)
