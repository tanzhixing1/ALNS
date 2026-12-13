from bench271 import OUT,src,read,digest,save
from statistics import mean
from audit_v25 import replay
from online_v27 import PDPTWInstance,assign,check

def report(n,ids):
    pairs=[]
    for i in ids:
        for s in (7,14,42):
            a,b=[read(OUT/f'{n}_{i}_{s}_{v}.json') for v in (27,271)]
            assert a['sha']==b['sha']==digest(src(n,i))
            assert len(b['history'])==100
            for key in ('history','final_routes','initial_routes','initial','upstream','destination','manifest','final'):
                assert a.get(key)==b.get(key),(n,i,s,key)
            def swaps(r):
                return [{k:v for k,v in x.items() if k!='cpu'} for x in r['swaps']]
            assert swaps(a)==swaps(b)
            raw=PDPTWInstance(src(n,i))
            d=assign(raw,b['destination'])
            replay(d,b['upstream'])
            if b['final']['feasible']:
                assert check(d,b['final_routes'],b['hub_limit'])['manifest']==b['manifest']
            pairs.append((a,b))
    for group in zip(*pairs):
        ok=[r for r in group if r['final']['feasible']]
        yield dict(n=n,arm=group[0]['variant'],count=len(group),valid=len(ok),
                   cost=mean(r['final']['objective'] for r in ok),
                   reuse=sum(r['sorties']>r['physical'] for r in ok),
                   **{k:mean(r[k] for r in group) for k in ('cpu','wall')},
                   **{k:mean(r[k] for r in ok) for k in ('physical','sorties')},
                   **{k:sum(r['acceleration'].get(k,0) for r in group)
                      for k in ('scores','fallback','overlap_skips','signature_hits')})

if __name__=='__main__':
    for name,ids in [('main',range(4,11)),('extra',range(1,4))]:
        data=[d for n in (50,100) for d in report(n,ids)]
        print(data)
        save(OUT/f'{name}.json',data)
