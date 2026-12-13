"""Run only after all three arms and the adjacent repeats have finished."""
from statistics import mean,median
from bench28 import jobs,path,src,digest,read,save,OUT
from audit28 import verify,PDPTWInstance,close
from collections import defaultdict

def row(job):
    n,i,s,a=job
    p=path(job)
    r=read(p)
    assert r['sha']==digest(src(n,i)) and r['job']==list(job)
    assert len(r['history'])==r['rounds']==100
    assert r['hub_limit']==(3 if n==50 else 4)
    direct=verify(PDPTWInstance(src(n,i)),r)
    if a!='B':
        rep=read(OUT/'matched'/p.name)
        for k in ('initial','initial_routes','history','final','final_routes','manifest','sha','destination'):
            assert rep[k]==r[k],(job,k)
    else:
        rep=r
    h=r['history']
    attempted=[x for x in h if x.get('cross',{}).get('tested')]
    linked=[x for x in attempted if x['cross']['move']]
    for x in linked:
        close(x['candidate_objective']+x['dock_saving'],x['cross']['base'])
    accepted=[x for x in linked if x['accepted']]
    move=r.get('cross')
    return dict(size=n,case=i,seed=s,arm=a,initial=r['initial'],cost=r['final']['objective'],
                feasible=int(r['final']['feasible']),cpu=r['cpu'],wall=r['wall'],
                paired_cpu=rep['cpu'],paired_wall=rep['wall'],
                valid_rounds=sum(x['candidate_feasible'] for x in h),
                physical=r['physical'],sorties=r['sorties'],reuse=int(r['physical']<r['sorties']),
                attempts=len(attempted),tests=sum(x['cross']['tested'] for x in attempted),
                linked=len(linked),accepted=len(accepted),accepted_fly=sum(x['cross']['move'][-1]!=-1 for x in accepted),
                cross=int(bool(move)),fly=int(bool(move) and move[-1]!=-1),direct=direct)

def summary(g):
    fields='initial cost cpu wall paired_cpu paired_wall physical sorties'.split()
    return {k:(mean if k in fields else sum)(x[k] for x in g) for k in list(g[0])[4:]}

def run():
    rows=[row(j) for j in jobs(['B','271','28'])]
    save(OUT/'details.json',rows)
    results={}
    for n in (50,100):
        arms={a:[r for r in rows if r['size']==n and r['arm']==a] for a in ('B','271','28')}
        out={a:summary(g) for a,g in arms.items()}
        results[n]=out
        for a,g in arms.items():
            print(n,a,{k:round(v,4) for k,v in out[a].items()})
        deltas=[]
        for b,c in zip(arms['271'],arms['28']):
            assert b['case']==c['case'] and b['seed']==c['seed']
            close(b['initial'],c['initial'])
            deltas.append(c['cost']-b['cost'])
        out['paired']=dict(better=sum(x<-1e-7 for x in deltas),equal=sum(abs(x)<=1e-7 for x in deltas),
                           worse=sum(x>1e-7 for x in deltas),median=median(deltas),
                           cases=[{a:mean(r['cost'] for r in g if r['case']==i) for a,g in arms.items()} for i in range(1,11)])
        print(out['paired'])
    save(OUT/'summary.json',results)
if __name__=='__main__':
    run()
