import json
from pathlib import Path
from statistics import mean
out=Path(__file__).parent/'selection_e'
def read(key):
    return json.loads((out/(key+'.json')).read_text())
report={}
for n in [20,50]:
    for init in ['staged','clean']:
        data=read(f'init_{n}_{init}')
        e=data['e']
        print(n,init,data['seconds'],e['objective'],{k:len(v) for k,v in e['violations'].items()})
    for mode in ['truck','layer','fast']:
        rows=[read(f'run_{n}_{seed}_{mode}') for seed in [7,14,42]]
        assert all(r['initial']==data['e']['objective'] and r['rounds']==20 for r in rows)
        costs=[r['final']['objective'] for r in rows if r['final']['feasible']]
        result=dict(seconds=mean(r['seconds'] for r in rows),feasible=len(costs),cost=mean(costs) if costs else None,
            improvements=sum(c<data['e']['objective']-1e-8 for c in costs),regret_rounds=[sum(v for k,v in r['actions'].items() if k.endswith('regret2')) for r in rows],
            bundle_trials=sum(r['stats']['trials'] for r in rows),pruned=sum(r['stats']['shortlisted'] for r in rows))
        report[f'{n}_{mode}']=result
        print(n,mode,result)
(out/'summary.json').write_text(json.dumps(report,indent=2))
