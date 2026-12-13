"""Overlay is part of the scored ALNS state, relaxed on destroy and rebuilt on repair."""
from unittest.mock import patch
from heapq import nsmallest
import layer_v25, layer_v2, online_v27 as base, online271, swap28
from dock28 import replay,options
from layer_v27 import allocate,PDPTWState,check

def link(routes):
    return next((r['dock'] for r in routes if 'dock' in r),None)

def validate(d,routes,limit):
    r=check(d,routes,limit)
    move=link(routes)
    if not r or not move:
        return r
    st=PDPTWState(d)
    st.routes=routes
    result=replay(st,move)
    if not result:
        return
    e,manifest,count=result
    return dict(final=e.to_dict(),physical=count,manifest=manifest,sorties=len(manifest))

def run(src,seed=7,rounds=100,limit=3):
    native=layer_v25.native
    ordinary=base.online_eval
    key=layer_v2.route_key
    events=[]
    def export(st):
        rows=key(st)
        if link(st.routes):
            rows[0]['dock']=link(st.routes)
        return rows
    def evaluate(st):
        move=link(st.routes)
        return replay(st,move)[0] if move else ordinary(st)

    def loop(data,algorithm,cfg):
        env=loop.__globals__
        remove,fix=env['destroy'],env['repair']
        def relax(st,*args):
            for r in st.routes:
                r.pop('dock',None)
            return remove(st,*args)
        def enhance(st,*args):
            fix(st,*args)
            e=ordinary(st)
            row=dict(tested=0,valid=0,base=e.objective,move=None)
            events.append(row)
            if not e.feasible:
                return
            best=e.objective
            # Screen by exact change in fixed + air distance cost. Only 6 replays.
            for delta,*move in nsmallest(6,options(st,allocate(st))):
                row['tested']+=1
                result=replay(st,move)
                if result:
                    row['valid']+=1
                    after=result[0].objective
                    assert abs(after-best-delta)<1e-6
                    if after<best-1e-7:
                        st.routes[0]['dock']=move
                        row.update(move=move,saving=best-after)
                        break
        with patch.dict(native.__globals__,build_initial_solution=env['build_initial_solution'],
                        repair=enhance,destroy=relax):
            result=native(data,algorithm,cfg)
            for h,row in zip(result.history,events):
                h['dock_saving']=row.get('saving',0.)
            return result
    with (patch.object(layer_v25,'run',swap28.run),
          patch.object(layer_v25,'native',loop),patch.object(base,'online_eval',evaluate),
          patch.object(layer_v2,'route_key',export),patch.object(base,'check',validate)):
        r=online271.run(src,seed,rounds,limit)
    assert len(events)==rounds
    for h,row in zip(r['history'],events):
        h['cross']=row
        if row['move']:
            h['repeat_sorties']+=int(row['move'][-1]!=-1)
            assert abs(h['candidate_objective']-row['base']+row['saving'])<1e-6
    r.update(variant='V28',cross=link(r['final_routes']))
    return r
