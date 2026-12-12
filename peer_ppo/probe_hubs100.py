"""Off-line sensitivity probe; no change to any solver move or input file."""
from concurrent.futures import ProcessPoolExecutor
import time
from adaptive100 import CASES, PDPTWInstance, OLD, INPUT, OUT, read, save
from layer_v23 import bounded, counts, audit
from layer_v2 import route_key
from combined import op, PDPTWState
from unittest.mock import patch


def probe(i):
    data=PDPTWInstance(INPUT/f'{i}.json')
    ref=read(OLD/f'r1_{i}_7_cap.json')
    base=PDPTWState.__init__
    def calibrated(st,d):
        base(st,d)
        st.penalty_wait_truck=st.penalty_wait_tractor=5/60
    rows=[]
    with bounded(3),patch.object(PDPTWState,'__init__',calibrated):
        for cid in [None,*data.containers]:
            row={'cid':cid}
            t=time.process_time()
            if cid:
                box=data.containers[cid]
                source=box['assigned_hub']
                target=next(h for h in data.hubs if h!=source)
                box['assigned_hub']=target
                row.update(src=source,dst=target,origin=box['origin'],port=box['origin'] in data.raw['ports_id'])
            try:
                st=op.build_initial_solution(data)
                e=st.evaluate()
                assert not audit(st.routes,3)
                if e.feasible:
                    assert st.served_nodes()==set(data.customers)
                    assert {r['container']:r['path'][3] for r in st.routes if r['type']=='tractor'}=={c:v['assigned_hub'] for c,v in data.containers.items()}
                row.update(ok=e.feasible,issues=list(e.violations),cost=e.objective if e.feasible else None,
                           vans=[counts(st.routes)[h] for h in data.hubs],routes=route_key(st),
                           wait=e.waiting_cost,tractor_km=sum(r['distance'] for r in st.routes if r['type']=='tractor'))
                if not cid:
                    assert row['routes']==ref['initial_routes'] and abs(row['cost']-ref['initial'])<1e-7
            except ValueError as err:
                if not cid or 'no insertion' not in str(err):
                    raise
                row.update(ok=False,issues=[str(err)],cost=None)
            finally:
                if cid:
                    box['assigned_hub']=source
            row['cpu']=time.process_time()-t
            rows.append(row)
    save(OUT/f'probe_{i}.json',rows)
    return i,rows[0]['cost'],min(r['cost'] for r in rows if r['ok'])


if __name__=='__main__':
    with ProcessPoolExecutor(3) as pool:
        for result in pool.map(probe,CASES):
            print(result,flush=True)
