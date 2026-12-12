"""V2.4 fixed-hub hybrid. Uses the original E-Layer repair and acceptance loop.

Serial only: the upstream E-Layer runner supplies repair via scoped patches.
"""
import argparse
import dataclasses
import json
import math
from collections import Counter
from unittest.mock import patch

import combined
from combined import op
from layer_v2 import fleet, local_repair, route_key
from layer_v23 import bounded, counts, audit


def run(path, seed=7, rounds=20, calibrated=True, limit=3):
    if rounds<1:
        raise ValueError('positive rounds required')
    native=combined.solve
    events=Counter()
    trace=[]
    extra={}

    def dispatch(data, algorithm, cfg):
        # Capture the E-Layer closure injected by combined.run, not plain D.
        layer=dispatch.__globals__['repair']
        g=native.__globals__
        build,destroy=g['build_initial_solution'],g['destroy']
        # B for medium cases; D's broad temperature on small cases.
        cfg=dataclasses.replace(cfg, remove_ratio=.05)
        if len(data.customers)>=25:
            cfg=dataclasses.replace(cfg,init_temp=data.vehicles['truck'].fixed_cost/math.log(5),
                                    cooling=.05**(1/max(rounds-1,1)))
        extra['config']=dataclasses.asdict(cfg)
        best=math.inf
        stale=0
        last_jump=last_extra=0

        def initial(d):
            nonlocal best
            st=build(d)
            e=st.evaluate()
            if e.feasible:
                best=e.objective
            extra.update(initial_routes=route_key(st),initial_fleet=fleet(st))
            return st

        def remove(st,idx,rng,ratio):
            nonlocal last_jump
            # E: use a single larger move after eight stagnant iterations.
            # Keep cascade and expensive worst-removal rounds small.
            t=len(trace)+1
            if stale>=8 and t-last_jump>=10 and idx in (0,3):
                ratio=.20
                last_jump=t
                events['large_moves']+=1
            trace.append(dict(before=fleet(st),stale_before=stale,ratio=ratio))
            return destroy(st,idx,rng,ratio)

        def fix(st,removed,idx,rng):
            nonlocal best,stale,last_extra
            row=trace[-1]
            eligible=idx==1 and len(removed)>=2
            mandatory=sum(data.drone_only(n) for n in removed)
            # F: occasionally allow a bundle even without two mandatory stops.
            wider=eligible and mandatory<2 and stale>=5 and len(trace)-last_extra>=6 and len(removed)<=5
            if wider:
                last_extra=len(trace)
                events['relaxed_bundle']+=1
            row.update(eligible=eligible,bundle=eligible and (mandatory>=2 or wider))
            if idx==2:
                # C's random local route, guarded by V2.3's fleet and hub limits.
                if stale>=4:
                    events['local_explore']+=1
                    for n in sorted(set(removed)-st.served_nodes()):
                        hubs=data.required_hubs(n)
                        ids=[r['id'] for r in st.routes if r['type']=='truck'
                             and (not hubs or hubs=={r['path'][0]})]
                        if not ids:
                            local_repair(st,[n],rng,events)
                            continue
                        chosen=rng.choice(ids)
                        opts=op.insertion_options(st,n,local_truck=chosen)
                        # Try one other compatible route before accepting a new van.
                        action=opts[0][1]
                        if action.kind in ('new_truck','new_carrier') and len(ids)>1:
                            events['local_alternate']+=1
                            other=next(i for i in ids if i!=chosen)
                            alt=op.insertion_options(st,n,local_truck=other)
                            if alt[0][0]<opts[0][0]:
                                action=alt[0][1]
                        op.apply_insertion(st,action)
                    st.prune_empty_trucks()
                else:
                    local_repair(st,removed,rng,events)
            elif eligible and not row['bundle']:
                op.repair(st,removed,idx,rng)
            else:
                layer(st,removed,idx,rng)
            row['candidate']=fleet(st)
            e=st.evaluate()
            if e.feasible and e.objective<best-1e-9:
                best=e.objective
                stale=0
            else:
                stale+=1

        with patch.dict(g,build_initial_solution=initial,destroy=remove,repair=fix):
            result=native(data,algorithm,cfg)
        prev=result.initial_objective
        for r,h in zip(trace,result.history,strict=True):
            r.update(h,worse=h['candidate_objective']>prev+1e-8)
            prev=h['current_objective']
        extra.update(history=trace,final_routes=route_key(result.best),final_fleet=fleet(result.best))
        return result

    with bounded(limit) as hub_events, patch.object(combined,'solve',dispatch):
        answer=combined.run(path,rounds=rounds,seed=seed,mode='layer',calibrated=calibrated)
    for stage in ('initial','final'):
        if audit(extra[stage+'_routes'],limit):
            raise ValueError('invalid fleet')
    return dict(answer,arm='hybrid',hub_limit=limit,hub_events=dict(hub_events),events=dict(events),**extra)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description='Use V2.4 calibration inputs in validation_v24/inputs.')
    parser.add_argument('path')
    parser.add_argument('--seed',type=int,default=7)
    parser.add_argument('--rounds',type=int,default=20)
    parser.add_argument('--uncalibrated',action='store_true',help='retain original waiting fees')
    args=parser.parse_args()
    r=run(args.path,args.seed,args.rounds,not args.uncalibrated)
    print(json.dumps(dict(cost=r['final']['objective'] if r['final']['feasible'] else None,
                          hubs=counts(r['final_routes']),events=r['events'],seconds=r['seconds'],
                          final=r['final']),indent=2))
