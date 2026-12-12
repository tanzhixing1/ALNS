"""Frozen fixed-hub validation. Serial, paired, counterbalanced, resumable."""
import json
import random
import sys
import time
from collections import Counter
from bench_v23 import OUT as REF, ARMS, ROUNDS, SEEDS, HERE, save, digest, run, previous
from combined import PDPTWInstance, PEER
from verify_layer_v2 import recheck

OUT=HERE/'validation_v24'
CASES=range(4,11)
INPUT=OUT/'inputs'


def prepare(i):
    src=PEER/'data/original/算例/50顾客'/f'complex_vrp_data_50_{i}.json'
    x=json.loads(src.read_text(encoding='utf-8-sig'))
    x['nodes']={k:[v/30 for v in xy] for k,xy in x['nodes'].items()}
    x['units']=dict(distance='km',speed='km/h',max_distance='legacy')
    x['max_drones_per_truck']=2
    for k,v in [('Tractor',28.62),('Truck',28.62),('Drone',6.44)]:
        x['parameters'][k]['fixed fee']=v
    x['parameters']['Drone'].update(load_capacity=30,energy_load_coefficient=.217/80,
                                   energy_base_coefficient=(.185+5*.217)/80)
    if i<4:
        assert x==json.loads((HERE/'scale52_calibrated/inputs'/src.name).read_text())
        return
    p=INPUT/f'{i}.json'
    if not p.exists():
        save(p,x)
    assert x==json.loads(p.read_text())
    data=PDPTWInstance(p)
    assert len(data.customers)==50 and len(data.hubs)==2
    return dict(source=digest(src),input=digest(p),hubs=data.hubs,
                requests={k:len(v) for k,v in x['orders'].items()},
                assignment={k:c['assigned_hub'] for k,c in data.containers.items()})


def validate(r):
    data=PDPTWInstance(INPUT/f"{r['index']}.json")
    assert len(r['history'])==r['rounds']==ROUNDS==20
    assert r['config']['remove_ratio']==.05 and r['config']['max_no_improve']==0
    for stage in ('initial','final'):
        e=recheck(data,r,stage)
        routes=r[stage+'_routes']
        assert {t['container']:t['path'][3] for t in routes if t['type']=='tractor'}=={c:v['assigned_hub'] for c,v in data.containers.items()}
        trucks=Counter(t['path'][0] for t in routes if t['type']=='truck')
        assert set(trucks)<=set(data.hubs)
        ok=max(trucks.values(),default=0)<=3
        if r['variant']!='control':
            assert ok
        r[stage+'_hubs']=[trucks[h] for h in data.hubs]
        r[stage+'_ok']=ok and e.feasible
        r[stage+'_issues']=list(e.violations)+([] if ok else ['hub_fleet'])
    r['cost']=r['final']['objective'] if r['final_ok'] else None
    r['improved']=(r['cost']<r['initial']-1e-7) if r['initial_ok'] and r['final_ok'] else None
    return r


def main():
    INPUT.mkdir(parents=True,exist_ok=True)
    for i in range(1,4): prepare(i)
    inputs={str(i):prepare(i) for i in CASES}
    assert len({v['input'] for v in inputs.values()})==7
    ref=json.loads((REF/'design.json').read_text())
    assert all(digest(HERE/k)==v for k,v in ref['sources'].items())
    old=json.loads((HERE/'ablation_v2/design.json').read_text())
    assert all(digest(PEER/'rl_alns'/k)==old['code'][k] for k in ['state.py','operators.py','problem.py','search.py'])
    blocks=[(i,s) for i in CASES for s in SEEDS]
    random.Random(240).shuffle(blocks)
    first=[[i,s,ARMS[(j+k)%3]] for j,(i,s) in enumerate(blocks) for k in range(3)]
    jobs=[[rep,*x] for rep,seq in [(1,first),(2,reversed(first))] for x in seq]
    design=dict(inputs=inputs,sources=ref['sources'],runner=digest(HERE/'bench_v24.py'),
                python=sys.version,jobs=jobs,rounds=ROUNDS,limit=3,
                selection='Maximize feasible pairs first. Within 0.5% of lowest common mean cost among tied arms, prefer lower paired mean seconds.')
    manifest=OUT/'design.json'
    if manifest.exists(): assert json.loads(manifest.read_text())==design
    else: save(manifest,design)
    starts={}
    for j,(rep,i,s,a) in enumerate(jobs,1):
        path=OUT/f'r{rep}_{i}_{s}_{a}.json'
        if path.exists():
            r=json.loads(path.read_text())
        else:
            solver=previous if a=='control' else run
            start=time.process_time()
            r=solver(INPUT/f'{i}.json','full' if a=='cap_cool' else 'no_sa',s,ROUNDS,True)
            r.update(cpu_including_load=time.process_time()-start,case=f'50_{i}',index=i,variant=a,
                     repetition=rep,sha256=inputs[str(i)]['input'])
            validate(r)
            save(path,r)
            print(j,rep,i,s,a,round(r['seconds'],2),r['final_hubs'],r['final_ok'],flush=True)
        assert starts.setdefault((i,a=='control'),r['initial_routes'])==r['initial_routes']
        if rep==2:
            prior=json.loads((OUT/f'r1_{i}_{s}_{a}.json').read_text())
            assert all(r[k]==prior[k] for k in ('history','final_routes','final','initial_routes'))


if __name__=='__main__':
    main()
