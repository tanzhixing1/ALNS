from combined import PEER
from layer_v26 import run
from concurrent.futures import ProcessPoolExecutor,as_completed
from time import process_time,perf_counter
from unittest.mock import patch
import layer_v23
from statistics import mean
from upstream_mixed import assign
from audit_v25 import replay
from evaluate25 import evaluate
from combined import PDPTWState
from collections import Counter
import random
from bench_v24 import HERE, INPUT as SOURCE, CASES, save, digest
from hybrid_v24 import read
from combined import PDPTWInstance

OUT = HERE / 'validation_v26_100'
INPUT = OUT / 'inputs'


def generate(i):
    x = read(PEER/'data/original/算例/100顾客'/f'complex_vrp_data_100_{i}.json')
    ref=read(SOURCE/f'{i}.json')
    for key in ('units','parameters','max_drones_per_truck'):
        x[key]=ref[key]
    x['nodes']={k:[z/30 for z in xy] for k,xy in x['nodes'].items()}
    rng = random.Random(250300 + i)
    x['description'] = f'Derived mixed case {i}: pickups end at the carrier home hub'
    boxes=list(x['containers'].values())
    old = x['orders']['delivery']
    outbound = set()
    small = rng.sample(range(20), 13)
    for k, b in enumerate(boxes):
        b['orders'] = rng.sample(b['orders'], 3 if k in small else 4)
        outbound.update(b['orders'])
    dual = set(rng.sample(sorted(outbound), 34))
    delivery, pickup = {}, {}
    for oid, ref in old.items():
        if oid in outbound:
            delivery[oid] = dict(ref, weight=rng.randint(1, 20))
        if oid not in outbound or oid in dual:
            pid = oid.replace('C_', 'P_')
            p = dict(ref, id=pid, weight=rng.randint(1, 20))
            p['origin'] = p.pop('destination')
            # One visit, one handling time. A dual pickup follows unloading.
            if oid in dual:
                p['service_time'] = 0.
            pickup[pid] = p
    for box in boxes:
        box['weight'] = sum(delivery[k]['weight'] for k in box['orders'])
    x['orders'] = dict(delivery=delivery, pickup=pickup)
    return x



def one(job):
    i,s=job
    p=INPUT/f'{i}.json'
    dest=OUT/f'{i}_{s}.json'
    if not dest.exists():
        t=process_time()
        w=perf_counter()
        native=layer_v23.run
        with patch.object(layer_v23,'run',lambda *a: native(*a,limit=4)):
            r=run(p,s)
        r.update(cpu=process_time()-t,wall=perf_counter()-w,sha=digest(p))
        save(dest,r)
    r=read(dest)
    assert r['sha']==digest(p) and len(r['history'])==100
    d=assign(PDPTWInstance(p),r['destination'])
    replay(d,r['upstream'])
    st=PDPTWState(d)
    st.routes=r['final_routes']
    for v in st.routes:
        if v['type']=='truck':
            v['carried_drones']=[f['id'] for f in st.routes if f.get('carrier')==v['id']]
    e=evaluate(st)
    assert e.to_dict()==r['final'] and not layer_v23.audit(st.routes,4)
    return [i,s,e.feasible,e.objective if e.feasible else None,r['cpu'],r['wall'],sum(bool(x['chosen']) for x in r['swaps']),r['initial'],[layer_v23.counts(st.routes)[h] for h in d.hubs]]

if __name__=='__main__':
    INPUT.mkdir(parents=True,exist_ok=True)
    for i in CASES:
        p=INPUT/f'{i}.json'
        x=generate(i)
        if not p.exists():save(p,x)
        assert read(p)==x and len(x['orders']['pickup'])==len(x['orders']['delivery'])==67
    rows=[]
    with ProcessPoolExecutor(9) as pool:
        for f in as_completed([pool.submit(one,(i,s)) for s in (7,14,42) for i in CASES]):
            rows.append(f.result())
            print(len(rows),rows[-1],flush=True)
    save(OUT/'summary.json',dict(fields='case seed feasible cost cpu wall swaps initial vans',runs=sorted(rows)))
    print([mean(r[k] for r in rows if r[k]!=None) for k in range(2,8)])
