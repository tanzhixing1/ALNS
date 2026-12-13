"""V2.5 swap loop with acceptance accounting for a subsequent docking decision."""
import math
import time
from unittest.mock import patch
import combined, layer_v25, layer_v23
from layer_v25 import build, active_run, PDPTWState, route_key, assignment, repair_bundle
from layer_v25 import build_initial_solution, destroy

def run(path,seed=7,arm='V25',rounds=100,interval=15):
    assert arm=='V25'
    native,evaluate,moves=layer_v25.native,layer_v25.evaluate,layer_v25.moves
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

    with (patch.object(PDPTWState,'evaluate',evaluate),patch.object(combined,'run',active_run),
          patch.object(combined,'solve',wrapped),
          patch.dict(native.__globals__,build_initial_solution=build)):
        r=layer_v23.run(path,'full',seed,rounds,True)
    for event in events:
        if event['chosen']:
            row=r['history'][event['round']-1]
            row['candidate']=[sum(x['type']==k for x in event['routes']) for k in ('truck','drone')]
            if 'dock_saving' in row:
                # With an online overlay the ordinary incumbent can differ from
                # the best decoded solution. A swap is still subject to SA.
                event.update(accepted=row['accepted'],decoded=row['candidate_objective'])
                assert abs(event['decoded']+row['dock_saving']-event['after'])<1e-7
            else:
                assert row['accepted'] and abs(row['best_feasible_objective']-event['after'])<1e-7
    r.update(variant=arm,swaps=events)
    return r
