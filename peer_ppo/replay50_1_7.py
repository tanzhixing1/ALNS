"""Offline diagnostic. Run after timing experiment, not concurrently."""
import json
from collections import Counter
from pathlib import Path
from unittest.mock import patch
from math import isclose
from scale52 import out, models, digest, PDPTWInstance, PaperPPO, QLearningAgent, SearchConfig, solve, solve_paper
from rl_alns.state import PDPTWState
from rl_alns.operators import build_initial_solution

def routes(st):
    # Ignore vehicle serial numbers; keep drone-to-carrier grouping and anchors.
    groups=[]
    for r in st.routes:
        if r['type']=='drone':
            continue
        drones=sorted((d['launch_node'],d['recover_node'],tuple(d['path'])) for d in st.routes
                      if d['type']=='drone' and d['carrier']==r['id'])
        groups.append((r['type'],str(r.get('container','')),tuple(r['path']),tuple(drones)))
    return sorted(groups)

def main():
    dest=Path(__file__).parent/'replay50_1_7'
    dest.mkdir(exist_ok=True)
    path=out/'inputs/complex_vrp_data_50_1.json'
    data=PDPTWInstance(path)
    old=PDPTWState.__init__
    def init(self,*args,**kw):
        old(self,*args,**kw)
        self.penalty_wait_truck=self.penalty_wait_tractor=5/60
    PDPTWState.__init__=init
    st=build_initial_solution(data)
    b=st.evaluate(); base=routes(st)
    def save(name,obj):
        (dest/name).write_text(json.dumps(obj,indent=2),encoding='utf8')
    save('baseline.json',dict(rounds=0,routes=base,**b.to_dict()))
    summary={}
    for name in ('alns','q','ppo'):
        ref=json.loads((out/f'50_1_7_{name}.json').read_text())
        assert ref['input_sha256']==digest(path) and isclose(ref['initial'],b.objective,abs_tol=1e-9,rel_tol=0)
        fn=solve_paper if name=='ppo' else solve
        agent=None
        if name!='alns':
            model=models/('ppo.npz' if name=='ppo' else 'q.json')
            assert digest(model)==ref['model_sha256']
            if name=='ppo':
                agent=PaperPPO();agent.load(model)
            else:
                agent=QLearningAgent.load(model)
        original=fn.__globals__['repair']
        rows=[]
        def repair(candidate,*args):
            ret=original(candidate,*args)
            # Evaluate a copy to avoid changing any cached information in the search.
            ev=candidate.clone().evaluate()
            rows.append(dict(routes=routes(candidate),**ev.to_dict()))
            return ret
        with patch.dict(fn.__globals__,repair=repair):
            res=fn(data,'alns' if name=='alns' else 'rl-alns',SearchConfig(seed=7,max_iter=64,max_no_improve=0,cooling=.9995),agent,False)
        assert len(rows)==len(res.history)==64 and isclose(res.best.evaluate().objective,ref['objective'],abs_tol=1e-9,rel_tol=0)
        curr=base
        for row,h in zip(rows,res.history):
            assert row['feasible']==h['candidate_feasible'] and isclose(row['objective'],h['candidate_objective'],abs_tol=1e-9,rel_tol=0)
            row.update(iteration=h['iteration'],action=h['action'],accepted=h['accepted'],different_initial=row['routes']!=base,
                       different_current=row['routes']!=curr)
            if h['accepted']: curr=row['routes']
        save(name+'.json',rows)
        summary[name]=dict(feasible=sum(r['feasible'] for r in rows),distinct=len({str(r['routes']) for r in rows}),
            different_initial=sum(r['different_initial'] for r in rows),feasible_changed=sum(r['different_initial'] and r['feasible'] for r in rows),
            accepted_changes=sum(r['different_current'] and r['accepted'] for r in rows),
            violation_rounds=dict(Counter(k for r in rows for k in r['violations'])),
            cheapest_feasible_candidate=min((r['objective'] for r in rows if r['feasible']),default=None),
            final_changed=routes(res.best)!=base)
        save('summary.json',summary)
if __name__=='__main__':
    main()
