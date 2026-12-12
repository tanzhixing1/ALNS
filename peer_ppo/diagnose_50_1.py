"""Trace the first fourth van and distinguish a quota from a feasible construction."""
from unittest.mock import patch
from collections import Counter
from contextlib import nullcontext
from bench_v23 import OUT, CASES, save
from layer_v23 import bounded,counts
from combined import PDPTWInstance,op,PDPTWState

def construct(mode):
    data=PDPTWInstance(CASES['50_1'])
    base_init=PDPTWState.__init__
    def init(st,d):
        base_init(st,d)
        st.penalty_wait_truck=st.penalty_wait_tractor=5/60
    events=[]
    with (patch.object(PDPTWState,'__init__',init),
          bounded(3) if mode!='old' else nullcontext()):
        opts=op.insertion_options
        def trace(st,node,**kw):
            cand=opts(st,node,**kw)
            if mode=='quota_only':
                cand=[(v,a) for v,a in cand if not (a.kind=='drone' and a.launch==a.recover and len(st.truck(a.route_id)['path'])>2)]
            a=cand[0][1]
            if a.kind in ('new_truck','new_carrier'):
                event=dict(node=node,prior=counts(st.routes),hub=a.hub,kind=a.kind)
                other=next((b for _,b in cand if b.kind not in ('new_truck','new_carrier')),None)
                if other:
                    trial=st.clone()
                    op.apply_insertion(trial,other)
                    e=trial.evaluate()
                    event.update(best_old=vars(other),conflicts={k:v for k,v in e.violations.items() if k!='missing_orders'})
                events.append(event)
            return cand
        with patch.object(op,'insertion_options',trace):
            st=op.build_initial_solution(data)
        e=st.evaluate()
    return dict(assignment={k:v['assigned_hub'] for k,v in data.containers.items()},
                demand={h:dict(customers=len(ns),weight=sum(data.weights(n)[0] for n in ns),
                               high=sum(data.drone_only(n) for n in ns)) for h in data.hubs
                        for ns in [[n for n in data.customers if data.required_hubs(n)=={h}]]},
                openings=events,hubs=counts(st.routes),evaluation=e.to_dict(),routes=st.routes)

if __name__=='__main__':
    results={mode:construct(mode) for mode in ('old','quota_only','cap')}
    assert results['old']['assignment']==results['quota_only']['assignment']==results['cap']['assignment']
    assert results['cap']['evaluation']['feasible']
    save(OUT/'trace_50_1.json',results)
    for mode,r in results.items():
        print(mode,r['hubs'],r['evaluation'],r['openings'][-1])
