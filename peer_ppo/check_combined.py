"""Run with python -B peer_ppo/check_combined.py."""
import json
from combined import PEER, run, PDPTWInstance, PDPTWState, proposals
from pathlib import Path

p=PEER/'rl_alns/examples/demo.json'
s=PDPTWState(PDPTWInstance(p))
t=s.new_vehicle('truck')
t['path']=[3,4,5,7,3]
plans=list(proposals(s,[6,8,9],2,3))
assert any(a==3 and b==5 and len(seq)==3 for _,_,a,b,seq in plans)
t['max_drones']=0
assert not list(proposals(s,[6,8,9],2,3))
results=[]
for seed in (7,14,42):
    group=[run(p,30,seed,m) for m in ('base','bundle','fast')]
    assert len({x['initial'] for x in group})==1
    assert all(x['rounds']==30 and x['final']['feasible'] for x in group)
    results.extend(group)
assert sum(x['stats']['feasible'] for x in results)>0
assert sum(x['stats']['shortlisted'] for x in results)>0
Path(__file__).with_name('combined_demo.json').write_text(json.dumps(results,indent=2))
for x in results:
    print(x['seed'],x['mode'],round(x['final']['objective'],5),round(x['seconds'],3),x['stats'])
