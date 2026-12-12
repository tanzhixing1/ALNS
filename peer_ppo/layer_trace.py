import json,time,random,dataclasses
from pathlib import Path
from unittest.mock import patch
import combined as c
from replay50_1_7 import routes

root=Path(__file__).resolve().parent
out=root/'layer_trace'
paths={20:root/'heldout52_final/instance_701.json',50:root/'scale52_calibrated/inputs/complex_vrp_data_50_1.json'}
clock=time.perf_counter
def snapshot(s):
    s=s.clone()
    e=s.evaluate()
    d=s.data
    fixed=sum(d.vehicles[r['type']].fixed_cost+(d.raw['parameters']['Trailer']['fixed fee'] if r['type']=='tractor' else 0) for r in s.routes)
    return dict(routes=routes(s),fixed=fixed,distance=e.transport_cost-fixed,
                trucks=sum(r['type']=='truck' for r in s.routes),drones=sum(r['type']=='drone' for r in s.routes),**e.to_dict())

def one(n,p,seed):
    rows=[]
    native=c.solve
    def instrument(data,alg,cfg):
        g=native.__globals__
        build,remove=g['build_initial_solution'],g['destroy']
        # combined.run installs its layer closure in the wrapper's globals.
        layer=instrument.__globals__['repair']
        def start(d):
            s=build(d)
            rows.append(dict(candidate=snapshot(s),seconds=clock()-t))
            return s
        def destroy(s,*args):
            before=routes(s)
            t0=clock()
            removed=remove(s,*args)
            rows.append(dict(before=before,removed_nodes=list(removed),destroy_s=clock()-t0,partial=routes(s)))
            return removed
        def fix(s,*args):
            t0=clock()
            layer(s,*args)
            rows[-1].update(repair_s=clock()-t0,candidate=snapshot(s),seconds=clock()-t)
        t=clock()
        with patch.dict(g,build_initial_solution=start,destroy=destroy,repair=fix):
            res=native(data,alg,dataclasses.replace(cfg,remove_ratio=p/100))
        assert len(res.history)==40
        for r,h in zip(rows[1:],res.history):
            r.update(h)
            assert abs(r['candidate']['objective']-h['candidate_objective'])<1e-7
        rows[-1]['seconds']=res.elapsed
        return res
    with patch.object(c,'solve',instrument):
        result=c.run(paths[n],40,seed,'layer',calibrated=n==50)
    if p==20:
        ref=json.loads((root/f'selection_e/run_{n}_{seed}_layer.json').read_text())
        assert abs(rows[20]['best_feasible_objective']-ref['final']['objective'])<1e-7
        assert all(sum(r['action']==k for r in rows[1:21])==v for k,v in ref['actions'].items())
    return dict(n=n,p=p,seed=seed,rows=rows,result=result)

if __name__=='__main__':
    out.mkdir(exist_ok=True)
    jobs=[(n,p,s) for n in paths for p in (5,10,15,20) for s in (7,14,42)]
    random.Random(77).shuffle(jobs)
    for n,p,s in jobs:
        dest=out/f'{n}_{p}_{s}_layer.json'
        if dest.exists(): continue
        x=one(n,p,s)
        dest.write_text(json.dumps(x,default=str))
        print(dest.name,round(x['result']['seconds'],2),x['result']['final']['objective'],flush=True)
