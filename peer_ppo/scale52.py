"""Held-out scale transfer; sequential timed searches; each row is resumable."""
import hashlib
import json
import statistics
import time
from pathlib import Path
from benchmark52 import PEER, PaperPPO, PDPTWInstance, QLearningAgent, SearchConfig, solve, solve_paper

root = Path(__file__).resolve().parent
out = root / 'scale52_calibrated'
models = root / 'heldout52_final'

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    out.mkdir(exist_ok=True)
    from rl_alns.state import PDPTWState
    original_init=PDPTWState.__init__
    def calibrated_init(self,*args,**kw):
        original_init(self,*args,**kw)
        self.penalty_wait_tractor=self.penalty_wait_truck=5/60
    PDPTWState.__init__=calibrated_init
    inputs=out/'inputs'
    inputs.mkdir(exist_ok=True)
    plan = [(n,i,s) for i in range(1,11) for s in (7,14,42) for n in (50,100)]
    for n,i,s in plan:
        source = PEER/'data/original/算例'/f'{n}顾客'/f'complex_vrp_data_{n}_{i}.json'
        path=inputs/source.name
        if not path.exists():
            a=json.loads(source.read_text(encoding='utf-8-sig'))
            a['nodes']={k:[v/30 for v in xy] for k,xy in a['nodes'].items()}
            a['units']=dict(distance='km',speed='km/h',max_distance='legacy')
            a['max_drones_per_truck']=2
            for kind,fee in [('Tractor',28.62),('Truck',28.62),('Drone',6.44)]:
                a['parameters'][kind]['fixed fee']=fee
            # Convert load-linear power to energy per kilometre at 80 km/h.
            a['parameters']['Drone'].update(load_capacity=30,energy_load_coefficient=.217/80,
                                            energy_base_coefficient=(.185+5*.217)/80)
            path.write_text(json.dumps(a),encoding='utf8')
        names = ['alns','q','ppo']
        k = (i+[7,14,42].index(s))%3
        initials = []
        for name in names[k:]+names[:k]:
            dest = out/f'{n}_{i}_{s}_{name}.json'
            if not dest.exists():
                data = PDPTWInstance(path)
                cfg = SearchConfig(seed=s,max_iter=64,max_no_improve=0,cooling=.9995)
                agent = QLearningAgent.load(models/'q.json') if name=='q' else None
                if name=='ppo':
                    agent = PaperPPO()
                    agent.load(models/'ppo.npz')
                t = time.perf_counter()
                result = (solve_paper if name=='ppo' else solve)(data,'alns' if name=='alns' else 'rl-alns',cfg,agent,False)
                elapsed = time.perf_counter()-t
                e = result.best.evaluate()
                assert result.iterations==64
                row = dict(n=n,instance=i,seed=s,method=name,rounds=result.iterations,initial=result.initial_objective,
                           feasible=e.feasible,cost=e.objective if e.feasible else None,objective=e.objective,penalty=e.penalty,
                           seconds=elapsed,input_sha256=digest(path),source_sha256=digest(source),model_sha256=digest(models/('q.json' if name=='q' else 'ppo.npz')) if name!='alns' else None)
                tmp=dest.with_suffix('.tmp')
                tmp.write_text(json.dumps(row,indent=2))
                tmp.replace(dest)
                print(dest.name,elapsed,e.feasible,flush=True)
            initials.append(json.loads(dest.read_text())['initial'])
        assert len(set(initials))==1
    for n in (50,100):
        for name in ('alns','q','ppo'):
            rows=[json.loads(p.read_text()) for p in out.glob(f'{n}_*_{name}.json')]
            costs=[r['cost'] for r in rows if r['feasible']]
            print(n,name,len(rows),len(costs),statistics.mean(costs) if costs else None,statistics.mean(r['seconds'] for r in rows))

if __name__=='__main__':
    main()
