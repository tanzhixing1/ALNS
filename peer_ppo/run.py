"""Independent PPO policy for the unchanged peer RL-ALNS environment."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
PEER = HERE.parent / "tvdctp_c_alns/RL_ALNS_整理版/RL_ALNS_整理版"
sys.path.insert(0, str(PEER))
from rl_alns.operators import ACTION_NAMES
from rl_alns.problem import PDPTWInstance
from rl_alns.search import solve, SearchConfig


class PPO:
    # Compatibility fields used by the original search logger.
    epsilon = None
    episodes = 0

    def __init__(self, seed=42):
        self.rng = np.random.default_rng(seed)
        self.params = {}
        for prefix, outputs in [('actor', len(ACTION_NAMES)), ('critic', 1)]:
            for suffix, shape in [('W', (13, 32)), ('b', (32,)),
                                  ('V', (32, outputs)), ('c', (outputs,))]:
                self.params[prefix+suffix] = (self.rng.normal(0, .12, shape)
                    if suffix in ('W','V') else np.zeros(shape))
        self.m = {k:np.zeros_like(v) for k,v in self.params.items()}
        self.v = {k:np.zeros_like(v) for k,v in self.params.items()}
        self.steps = 0
        self.buffer = []

    def features(self, state):
        x = np.zeros(13)
        x[np.array([0,5,8,11])+state] = 1
        return x

    def forward(self, key, x):
        p = self.params
        h = np.tanh(x @ p[key+'W'] + p[key+'b'])
        z = h @ p[key+'V'] + p[key+'c']
        if key == 'actor':
            z = np.exp(z-z.max(axis=-1,keepdims=True))
            z /= z.sum(axis=-1,keepdims=True)
        return h,z

    def choose(self, state, rng, training=True):
        _, probs = self.forward('actor', self.features(state))
        return rng.choices(range(len(probs)), weights=probs, k=1)[0]

    def update(self, state, action, reward, next_state, terminal):
        x = self.features(state)
        old = self.forward('actor', x)[1][action]
        value = self.forward('critic', x)[1].item()
        self.buffer.append((x, action, reward, old, value))
        if terminal or len(self.buffer)>=32:
            tail = 0 if terminal else self.forward('critic',self.features(next_state))[1].item()
            self.fit(tail)

    def fit(self, tail):
        x,a,r,old,val = map(np.asarray,zip(*self.buffer))
        returns = np.zeros(len(r))
        for i in reversed(range(len(r))):
            tail = r[i]+.95*tail
            returns[i] = tail
        adv = returns-val
        if len(adv)>1 and adv.std()>1e-8:
            adv = (adv-adv.mean())/adv.std()
        idx = np.arange(len(a))
        for _ in range(10):
            ha,pi = self.forward('actor',x)
            hc,pred = self.forward('critic',x)
            ratio = pi[idx,a]/old
            active = np.where(adv>=0, ratio<=1.2, ratio>=.8)
            # Gradient of negative clipped policy gain w.r.t. softmax logits.
            da = pi.copy()
            da[idx,a] -= 1
            da *= (active*adv*ratio/len(a))[:,None]
            self.steps += 1
            for key,h,dz in [('actor',ha,da),('critic',hc,(pred-returns[:,None])/len(a))]:
                dh = (dz @ self.params[key+'V'].T)*(1-h*h)
                for suffix,g in [('W',x.T@dh),('b',dh.sum(0)),('V',h.T@dz),('c',dz.sum(0))]:
                    k=key+suffix
                    self.m[k]=.9*self.m[k]+.1*g
                    self.v[k]=.999*self.v[k]+.001*g*g
                    self.params[k]-=.001*(self.m[k]/(1-.9**self.steps))/(np.sqrt(self.v[k]/(1-.999**self.steps))+1e-8)
        self.buffer.clear()

    def save(self,path):
        with path.open('xb') as f:
            np.savez(f,actions=np.array(ACTION_NAMES),**self.params)

    def load(self,path):
        with np.load(path,allow_pickle=False) as saved:
            if tuple(saved['actions'])!=tuple(ACTION_NAMES):
                raise ValueError('incompatible action names')
            for k,v in self.params.items():
                w=saved[k]
                if w.shape!=v.shape or not np.isfinite(w).all():
                    raise ValueError('invalid checkpoint '+k)
                self.params[k]=w.copy()


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('mode',choices=['train','eval'])
    ap.add_argument('--instance',type=Path,default=PEER/'data/generated/20_seed42.json')
    ap.add_argument('--model',type=Path,required=True)
    ap.add_argument('--rounds',type=int,default=64)
    ap.add_argument('--episodes',type=int,default=1)
    ap.add_argument('--seed',type=int,default=42)
    args=ap.parse_args()
    if min(args.rounds,args.episodes)<1: ap.error('positive rounds and episodes required')
    if args.mode=='train' and args.model.exists(): ap.error('choose a new checkpoint filename')
    agent=PPO(args.seed)
    train=args.mode=='train'
    if not train:agent.load(args.model)
    data=PDPTWInstance(str(args.instance))
    before={k:v.copy() for k,v in agent.params.items()}
    for i in range(args.episodes):
        result=solve(data,'rl-alns',SearchConfig(seed=args.seed+i,max_iter=args.rounds,max_no_improve=0),agent,train)
        summary=result.summary()
        print(json.dumps(dict(seed=args.seed+i,rounds=result.iterations,initial=result.initial_objective,
              cost=result.best_cost,feasible=summary['feasible'],seconds=result.elapsed,
              steps=agent.steps,actions_used=sum(v>0 for v in result.operator_counts.values()))),flush=True)
    for prefix in ['actor','critic']:
        delta=max(float(np.max(abs(v-before[k]))) for k,v in agent.params.items() if k.startswith(prefix))
        print(prefix,'maximum parameter change',delta)
        if not np.isfinite(delta) or (not train and delta!=0):raise RuntimeError('invalid parameter change')
    if train: agent.save(args.model)

if __name__=='__main__':main()
