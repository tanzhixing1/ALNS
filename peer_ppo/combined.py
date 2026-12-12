"""Standalone ALNS extension; run as a script. No changes to peer files or policies."""
import argparse
import heapq
import json
import random
from unittest.mock import patch
from run import PEER, PDPTWInstance, SearchConfig, solve
from rl_alns import operators as op
from rl_alns.state import PDPTWState


def proposals(st, nodes, span, stops):
    d=st.data
    for tr in st.routes:
        if tr['type']!='truck' or len(tr['carried_drones'])>=tr['max_drones']:
            continue
        path=tr['path']
        pool={n for n in nodes if not d.required_hubs(n) or d.required_hubs(n)=={path[0]}}
        if len(pool)<2:
            continue
        for i,a in enumerate(path[:-1]):
            for b in path[i+1:i+span+1]:
                seq=[]
                left=pool.copy()
                last=a
                km=0.
                while left and len(seq)<stops:
                    node=min(left,key=lambda n:(not d.drone_only(n),d.distance('drone',last,n),n))
                    left.remove(node)
                    km+=d.distance('drone',last,node)
                    last=node
                    seq.append(node)
                    if len(seq)>=2:
                        yield ((km+d.distance('drone',last,b))/len(seq),tr['id'],a,b,tuple(seq))


def run(path, rounds=4, seed=7, mode='bundle', limit=3, span=2, stops=3, calibrated=False):
    if limit<1 or span<1 or not 2<=stops<=4 or mode not in ('base','bundle','fast','truck','layer'):
        raise ValueError('invalid search parameters')
    data=PDPTWInstance(path)
    stats=dict(trials=0,feasible=0,wins=0,shortlisted=0)
    def repair(st,removed,index,rng):
        if index==3 and mode in ('truck','layer'):
            # Never put a mandatory drone customer on a truck.
            high=[n for n in removed if data.drone_only(n)]
            low=[n for n in removed if not data.drone_only(n)]
            if mode=='layer':
                op.repair(st,high,0,rng)
            options=op.insertion_options
            def ground(state,n,**kw):
                actions=[op.Insertion('truck',n,r['id'],i) for r in state.routes
                         if r['type']=='truck' and (not data.required_hubs(n) or data.required_hubs(n)=={r['path'][0]})
                         for i in range(1,len(r['path']))]
                actions.append(op.Insertion('new_truck',n,hub=data.preferred_hub(n)))
                return sorted(((op._candidate_cost(state,a),a) for a in actions), key=lambda x:x[0])
            with patch.object(op,'insertion_options',ground):
                op.repair(st,low,3,rng)
            if mode=='truck':
                op.repair(st,high,0,rng)
            return
        if mode=='fast' and index==3:
            # Approximate regret: shortlist by geometric detour before full scoring.
            original=op._candidate_cost
            def shortlist(state,n,**kw):
                def proxy(s,a):
                    if a.kind=='truck':
                        path=s.truck(a.route_id)['path']
                        l,r=path[a.position-1:a.position+1]
                        dist=lambda x,y:data.distance('truck',x,y)
                        return dist(l,n)+dist(n,r)-dist(l,r)
                    if a.kind=='drone':
                        return data.distance('drone',a.launch,n)+data.distance('drone',n,a.recover)
                    return 0.
                with patch.object(op,'_candidate_cost',proxy):
                    opts=options(state,n,**kw)
                kept=[]
                for kind in ('truck','drone','drone_existing','new_carrier','new_truck'):
                    matches=[a for _,a in opts if a.kind==kind]
                    kept.extend(matches[:limit] if kind in ('truck','drone') else matches)
                stats['shortlisted']+=len(opts)-len(kept)
                return sorted(((original(state,a),a) for a in kept), key=lambda x:x[0])
            options=op.insertion_options
            with patch.object(op,'insertion_options',shortlist):
                return op.repair(st,removed,index,rng)
        if mode=='base' or index!=1 or len(removed)<2:
            return op.repair(st,removed,index,rng)
        start=st.clone()
        op.repair(st,removed,index,rng)
        best=st.evaluate()
        for _,tid,a,b,seq in heapq.nsmallest(limit,proposals(start,removed,span,stops)):
            trial=start.clone()
            dr=trial.new_vehicle('drone',carrier=tid,launch_node=a,recover_node=b)
            dr['path']=[a,*seq,b]
            op.repair(trial,sorted(set(removed)-set(seq)),0,random.Random(seed))
            e=trial.evaluate()
            stats['trials']+=1
            stats['feasible']+=int(e.feasible)
            if e.feasible and (not best.feasible or e.objective<best.objective):
                st.routes,st._next_id=trial.routes,trial._next_id
                best=e
                stats['wins']+=1
    cfg=SearchConfig(seed=seed,max_iter=rounds,max_no_improve=0,cooling=.9995)
    init=PDPTWState.__init__
    def initialize(st,d):
        init(st,d)
        if calibrated:
            st.penalty_wait_truck=st.penalty_wait_tractor=5/60
    with patch.object(PDPTWState,'__init__',initialize),patch.dict(solve.__globals__,repair=repair):
        res=solve(data,'alns',cfg)
    return dict(mode=mode,seed=seed,rounds=res.iterations,seconds=res.elapsed,initial=res.initial_objective,
                final=res.best.evaluate().to_dict(),stats=stats,actions=res.operator_counts)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('path',nargs='?',default=PEER/'rl_alns/examples/demo.json')
    parser.add_argument('--mode',choices=['base','bundle','fast','truck','layer'],default='bundle')
    parser.add_argument('--calibrated',action='store_true',help='Use only on already calibrated JSON; sets waiting fee to 5/60')
    for k,v in dict(rounds=4,seed=7,span=2,stops=3,limit=3).items():
        parser.add_argument('--'+k,type=int,default=v)
    print(json.dumps(run(**vars(parser.parse_args()))))
