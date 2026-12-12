"""V2.3: fixed warehouse assignments, bounded van fleets. Serial use only."""
import argparse
import json
from contextlib import contextmanager
from collections import Counter
from unittest.mock import patch
from combined import op, PDPTWState
from layer_v2 import run as previous


def counts(routes):
    return Counter(r['path'][0] for r in routes if r['type']=='truck')


def audit(routes, limit):
    return {h:n for h,n in counts(routes).items() if n>limit}


@contextmanager
def bounded(limit):
    if not isinstance(limit,int) or limit<1:
        raise ValueError('positive van limit required')
    evaluate=PDPTWState.evaluate
    create=PDPTWState.new_vehicle
    options=op.insertion_options
    score=op._candidate_cost
    repair=op.repair
    events=Counter()

    def checked(st):
        e=evaluate(st)
        excess=audit(st.routes,limit)
        if excess:
            e.violations['hub_fleet']=list(excess.items())
            surcharge=sum(n-limit for n in excess.values())*st.penalty_missing
            e.penalty+=surcharge
            e.objective+=surcharge
            e.feasible=False
        return e

    def guarded(st,kind,**kw):
        if kind=='truck' and counts(st.routes)[kw.get('hub',st.data.hub_id)]>=limit:
            raise ValueError('hub fleet exhausted')
        return create(st,kind,**kw)

    def cost(st,a):
        # Also used by the separate truck-only shortlist inside Layer Regret.
        if a.kind in ('new_truck','new_carrier') and counts(st.routes)[a.hub]>=limit:
            events['blocked']+=1
            return float('inf')
        return score(st,a)

    def screened(st,node,*,local_truck=None):
        choices=[x for x in options(st,node,local_truck=local_truck) if x[0]!=float('inf')]
        # Allow hub departure and return on the same occupied van when full.
        required=st.data.required_hubs(node)
        used=counts(st.routes)
        for tr in st.routes:
            if tr['type']!='truck' or len(tr['path'])<=2 or len(tr['carried_drones'])>=tr['max_drones']:
                continue
            hub=tr['path'][0]
            if used[hub]<limit or (required and required!={hub}) or local_truck not in (None,tr['id']):
                continue
            a=op.Insertion('drone',node,tr['id'],launch=hub,recover=hub)
            choices.append((score(st,a),a))
        choices.sort(key=lambda x:x[0])
        if not choices and local_truck is not None:
            return screened(st,node)
        if not choices:
            raise ValueError(f'no insertion under van limit: {node}')
        return choices

    def bounded_repair(st, removed, index, rng):
        if index!=3:
            return repair(st,removed,index,rng)
        # The V2 ground-only Regret closure generates its own new_truck
        # alternative. Drop blocked actions before computing the second cost.
        ground=op.insertion_options
        def filtered(state,node,**kw):
            valid=[x for x in ground(state,node,**kw) if x[0]!=float('inf')]
            if not valid:
                raise ValueError(f'no ground insertion under van limit: {node}')
            return valid
        with patch.object(op,'insertion_options',filtered):
            return repair(st,removed,index,rng)

    with (patch.object(PDPTWState,'evaluate',checked), patch.object(PDPTWState,'new_vehicle',guarded),
          patch.object(op,'_candidate_cost',cost), patch.object(op,'insertion_options',screened),
          patch.object(op,'repair',bounded_repair)):
        yield events


def run(path,arm='no_sa',seed=7,rounds=20,calibrated=False,limit=3):
    with bounded(limit) as events:
        r=previous(path,arm,seed,rounds,calibrated)
        r['hub_limit']=limit
        r['hub_events']=dict(events)
        for key in ['initial','final']:
            if audit(r[key+'_routes'],limit):
                raise ValueError('invalid fleet: '+key)
        return r


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('path')
    p.add_argument('--arm',default='no_sa')
    p.add_argument('--seed',type=int,default=7)
    p.add_argument('--rounds',type=int,default=20)
    p.add_argument('--calibrated',action='store_true')
    p.add_argument('--limit',type=int,default=3)
    print(json.dumps(run(**vars(p.parse_args())),indent=2))
