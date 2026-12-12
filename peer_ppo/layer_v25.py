"""Shared V2.5 accounting, adapters for B and V24, B plus low-frequency hub search."""
import heapq
import math
import random
import time
from unittest.mock import patch
import combined
import layer_v23
import layer_v24
from combined import PDPTWInstance, PDPTWState, SearchConfig, proposals, op
from layer_v2 import route_key
from upstream25 import assign, assignment
from evaluate25 import evaluate


def order_key(d,n):
    return not d.drone_only(n),min(o.latest for o in d.node_orders[n]),n


def build(d):
    st=PDPTWState(d)
    for n in sorted(d.customers,key=lambda n:order_key(d,n)):
        op.repair(st,[n],0,random.Random(0))
    return st


def active_run(path, rounds=4, seed=7, mode='bundle', limit=3, span=2, stops=3, calibrated=False):
    if limit<1 or span<1 or not 2<=stops<=4 or mode not in ('base','bundle','truck','layer'):
        raise ValueError('invalid search parameters')
    data=PDPTWInstance(path)
    data=assign(data,assignment(data))
    stats=dict(trials=0,feasible=0,wins=0,shortlisted=0)
    def repair(st,removed,index,rng):
        data=st.data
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
    with patch.object(PDPTWState,'__init__',initialize),patch.dict(combined.solve.__globals__,repair=repair):
        res=combined.solve(data,'alns',cfg)
    return dict(destination=assignment(res.best.data),upstream=res.best.data.up,mode=mode,seed=seed,rounds=res.iterations,seconds=res.elapsed,initial=res.initial_objective,
                final=res.best.evaluate().to_dict(),stats=stats,actions=res.operator_counts)



def moves(st, tried):
    """Rank without any precomputed trial costs or instance-specific box lists."""
    d=st.data
    plan=assignment(d)
    for c,box in d.containers.items():
        old=plan[c]
        target=next(h for h in d.hubs if h!=old)
        if (c,target) in tried:
            continue
        v=assign(d,{**plan,c:target})
        nodes={d.orders['delivery',str(x)].node for x in box['orders']}
        # Approximate slack via flight count and van loads; used only for ranking.
        score=v.up['total']
        for h in d.hubs:
            pool=[n for n in d.customers if h in v.required_hubs(n)]
            total=sum(d.weights(n)[0] for n in pool)
            air=sum(d.weights(n)[0] for n in pool if d.drone_only(n))
            flights=math.ceil(air/d.vehicles['drone'].capacity)
            floor=max(int(bool(pool)),math.ceil(total/d.vehicles['truck'].capacity),
                      math.ceil(flights/d.max_drones_per_truck))
            score+=d.vehicles['truck'].fixed_cost*floor+d.vehicles['drone'].fixed_cost*flights
        score+=sum(d.distance('truck',target,n)-d.distance('truck',old,n) for n in nodes)*.79
        yield score,c,target,v,nodes


def repair_bundle(st,view,nodes):
    # Invalidate entire affected flights, missing anchors and all crew-dependent
    # customers. Re-time unchanged routes against the new unload times as well.
    partial=st.clone()
    partial.data=view
    pool=set(partial.remove_customers(nodes))
    partial.prune_empty_trucks()
    # Alternative bundle releases the least populated source van in full.
    src=next(iter(st.data.required_hubs(min(nodes))))
    vehicles=[r for r in partial.routes if r['type']=='truck' and r['path'][0]==src]
    variants=[(partial,pool,'linked')]
    if len(vehicles)>1:
        def served(tr):
            return set(tr['path'][1:-1]) | {n for f in partial.routes if f.get('carrier')==tr['id']
                                           for n in f['path'][1:-1]}
        tail=min(map(served,vehicles),key=len)
        if 0<len(tail)<=10:
            compact=partial.clone()
            extra=compact.remove_customers(tail)
            compact.prune_empty_trucks()
            variants.append((compact,pool.union(extra),'compact'))
    for trial,group,kind in variants:
        try:
            for n in sorted(group,key=lambda n:order_key(view,n)):
                opts=op.insertion_options(trial,n)
                op.apply_insertion(trial,opts[0][1])
        except ValueError as exc:
            if 'no insertion under van limit' not in str(exc):
                raise
            continue
        trial.prune_empty_trucks()
        e=trial.evaluate()
        if e.feasible:
            yield e.objective,trial,kind,sorted(group)


# V2 dispatch installs these three names on the wrapped solver's globals.
build_initial_solution=build
destroy=op.destroy
native=combined.solve


def run(path,seed=7,arm='V25',rounds=100,interval=15):
    events=[]
    def wrapped(data,algorithm,cfg):
        start,remove,fix=build_initial_solution,destroy,repair
        tried=set()
        best=None
        best_cost=math.inf
        step=0

        def initial(d):
            nonlocal best,best_cost
            st=start(d)
            e=st.evaluate()
            if e.feasible:
                best,best_cost=st.clone(),e.objective
            return st

        def improve(st,removed,idx,rng):
            nonlocal best,best_cost,step
            step+=1
            fix(st,removed,idx,rng)
            base=st.evaluate()
            if base.feasible and base.objective<best_cost:
                best,best_cost=st.clone(),base.objective
            if not interval or step%interval or best is None:
                return
            tick=time.process_time()
            shortlist=sorted(moves(best,tried),key=lambda m:(m[0],m[1]))
            if not shortlist:
                return
            old=assignment(best.data)
            event=dict(round=step,before=best_cost,ordinary=base.objective,ordinary_ok=base.feasible,
                       from_map=old,tests=[],chosen=None)
            selected=None
            for _,c,h,v,nodes in shortlist[:2]:
                tried.add((c,h))
                trial=dict(box=c,src=old[c],dst=h,nodes=sorted(nodes),feasible=[])
                event['tests'].append(trial)
                for objective,state,kind,affected in repair_bundle(best,v,nodes):
                    trial['feasible'].append(dict(cost=objective,kind=kind,affected=affected))
                    if objective<best_cost-1e-7 and (selected is None or objective<selected[0]):
                        selected=(objective,state)
                        event['chosen']=dict(box=c,src=old[c],dst=h,kind=kind,affected=affected)
            if selected:
                best_cost,state=selected
                st.data,st.routes,st._next_id=state.data,state.routes,state._next_id
                best=st.clone()
                event.update(routes=route_key(st),destination=assignment(st.data))
            event.update(after=best_cost,cpu=time.process_time()-tick)
            events.append(event)

        with patch.dict(native.__globals__,build_initial_solution=initial,destroy=remove,repair=improve):
            return native(data,algorithm,cfg)

    if arm not in ('V25','B','V24'):
        raise ValueError(arm)
    with (patch.object(PDPTWState,'evaluate',evaluate),patch.object(combined,'run',active_run),
          patch.object(combined,'solve',wrapped if arm=='V25' else native),
          patch.dict(native.__globals__,build_initial_solution=build)):
        if arm=='V24':
            r=layer_v24.run(path,seed,rounds,True)
        else:
            r=layer_v23.run(path,'full',seed,rounds,True)
    for event in events:
        if event['chosen']:
            row=r['history'][event['round']-1]
            row['candidate']=[sum(x['type']==k for x in event['routes']) for k in ('truck','drone')]
            assert row['accepted'] and abs(row['best_feasible_objective']-event['after'])<1e-7
    r.update(variant=arm,swaps=events)
    return r


if __name__=='__main__':
    import argparse,json
    from bench_v24 import INPUT
    p=argparse.ArgumentParser()
    p.add_argument('index',type=int,choices=range(4,11))
    p.add_argument('--arm',choices=['V25','B','V24'],default='V25')
    p.add_argument('--seed',type=int,default=7)
    p.add_argument('--rounds',type=int,default=100)
    args=p.parse_args()
    r=run(INPUT/f'{args.index}.json',args.seed,args.arm,args.rounds)
    print(json.dumps({k:r[k] for k in ('initial','final','seconds','destination','upstream')},indent=2))
