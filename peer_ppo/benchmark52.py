"""Predeclared split; invoke with a new output directory for each run."""
import argparse,hashlib,json,statistics,time
from pathlib import Path
from paper52 import PaperPPO,solve_paper
from run import PEER,PDPTWInstance,SearchConfig,solve
from rl_alns.rl import QLearningAgent
from tools.generate_instance import generate
import numpy as np

def experiment(out):
    out.mkdir(exist_ok=False,parents=True)
    train=list(range(101,107)); test=[701,702,703]; seeds=[7,14,42,77,98]
    def dump(n,obj):
        (out/n).write_text(json.dumps(obj,indent=2,default=str),encoding='utf8')
    hashes={}
    for i in train+test:
        raw=generate(20,i)
        dump(f'instance_{i}.json',raw)
        hashes[i]=hashlib.sha256(json.dumps(raw['nodes'],sort_keys=True).encode()).hexdigest()
    assert len(set(hashes.values()))==len(hashes)
    dump('design.json',dict(train=train,test=test,search_seeds=seeds,customers=20,rounds=64,geometry_hash=hashes,window=8,alpha=.2))
    q=QLearningAgent();p=PaperPPO(42)
    def one(i,seed,name,learning):
        data=PDPTWInstance(str(out/f'instance_{i}.json'))
        cfg=SearchConfig(seed=seed,max_iter=64,max_no_improve=0)
        t=time.perf_counter()
        if name=='ppo':res=solve_paper(data,'rl-alns',cfg,p,learning)
        else:res=solve(data,'alns' if name=='alns' else 'rl-alns',cfg,q,learning)
        elapsed=time.perf_counter()-t
        e=res.best.evaluate()
        assert res.iterations==64 and np.isfinite(e.objective)
        return dict(instance=i,seed=seed,method=name,rounds=res.iterations,cost=e.objective,initial=res.initial_objective,seconds=elapsed,feasible=e.feasible)
    training=[]
    for i in train:
        for name in ['ppo','q']:
            training.append(one(i,1100+i,name,True))
        dump('training.json',training)
        print('train',i,flush=True)
    p.save(out/'ppo.npz');q.save(out/'q.json')
    p=PaperPPO();p.load(out/'ppo.npz');q=QLearningAgent.load(out/'q.json')
    snapshot={k:v.copy() for k,v in p.params.items()}
    q_before=json.dumps([str(q.q),str(q.visits),q.epsilon,q.updates,q.episodes])
    rows=[]
    for i in test:
        for j,seed in enumerate(seeds):
            methods=['alns','q','ppo'];shift=(i+j)%3
            group=[one(i,seed,name,False) for name in methods[shift:]+methods[:shift]]
            assert len({r['initial'] for r in group})==1
            rows.extend(group);dump('test.json',rows)
        print('test',i,flush=True)
    assert all(np.array_equal(snapshot[k],v) for k,v in p.params.items()) and p.steps==0
    assert q_before==json.dumps([str(q.q),str(q.visits),q.epsilon,q.updates,q.episodes])
    stats={}
    for name in ['alns','q','ppo']:
        rr=[r for r in rows if r['method']==name]
        good=[r['cost'] for r in rr if r['feasible']]
        stats[name]=dict(n=len(rr),rounds=sum(r['rounds'] for r in rr),feasible=len(good),mean_cost=statistics.mean(good) if good else None,mean_seconds=statistics.mean(r['seconds'] for r in rr))
    dump('summary.json',stats);print(stats)
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('out',type=Path);experiment(parser.parse_args().out)
