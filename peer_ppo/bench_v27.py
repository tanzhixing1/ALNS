from cases_mixed import HERE,read,save,digest
from layer_v27 import improve,check,PDPTWInstance,assign
from statistics import mean
from time import process_time,perf_counter
from collections import Counter

OUT=HERE/'validation_v27'


def one(n,i,s):
    folder=HERE/('validation_mixed' if n==50 else 'validation_v26_100')
    src=folder/'inputs'/f'{i}.json'
    ref=HERE/'validation_v26'/f'{i}_{s}_V26.json' if n==50 else folder/f'{i}_{s}.json'
    b=read(ref)
    assert b['sha']==digest(src) and b['rounds']==100
    t=process_time()
    w=perf_counter()
    r=improve(src,b)
    r.update(cpu=process_time()-t,wall=perf_counter()-w,reference=digest(ref))
    d=assign(PDPTWInstance(src),r['destination'])
    assert d.up==b['upstream']
    assert check(d,r['routes'],b['hub_limit'])['manifest']==r['manifest']
    assert r['final']['objective']<=r['base_cost']+1e-7
    flights=[f for f in r['routes'] if f['type']=='drone']
    assert Counter(f['id'] for f in flights)==Counter(x['flight'] for x in r['manifest'])
    assert Counter(x for f in r['routes'] for x in f['path'][1:-1])==Counter(d.customers)
    end={}
    for m in r['manifest']:
        k=m['van'],m['slot']
        assert m['slot']<2 and m['launch']>=end.get(k,0) and m['energy']<=13.8+1e-9
        end[k]=m['recover']
    assert len(end)==r['physical']
    cost=d.up['total']+6.44*len(end)
    for f in r['routes']:
        p=f['path']
        cost+=28.62*(f['type']=='truck')+sum(d.distance(f['type'],a,z) for a,z in zip(p,p[1:]))*d.vehicles[f['type']].distance_cost
    assert abs(cost-r['final']['objective'])<1e-7
    save(OUT/f'{n}_{i}_{s}.json',r)
    return [i,s,r['base_cost'],cost,r['base_drones'],len(end),len(flights),r['cpu'],r['wall']]


if __name__=='__main__':
    OUT.mkdir(exist_ok=True)
    for n in (50,100):
        rows=[one(n,i,s) for i in range(4,11) for s in (7,14,42)]
        save(OUT/f'summary_{n}.json',dict(fields='case seed before after drones_before drones_after sorties extra_cpu extra_wall',rows=rows))
        print(n,list(map(mean,zip(*rows))),sum(x[2]-x[3]>1e-7 for x in rows),sum(x[6]>x[5] for x in rows),max(rows,key=lambda x:x[2]-x[3]),flush=True)
