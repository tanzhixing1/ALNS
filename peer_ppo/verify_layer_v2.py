"""Validate exported solutions from scratch, without running another search."""
from collections import Counter
from pathlib import Path
import json
from math import isclose

from layer_ablation import OUT, CASES, digest, ARMS, SEEDS, ROUNDS
from layer_v2 import fleet
from combined import PDPTWInstance, PDPTWState


def recheck(data, row, prefix):
    st=PDPTWState(data)
    if row['case'].startswith('50_'):
        st.penalty_wait_truck=st.penalty_wait_tractor=5/60
    st.routes=[dict(r) for r in row[prefix+'_routes']]
    assert len({(r['type'],r['id']) for r in st.routes})==len(st.routes)
    for r in st.routes:
        if r['type']=='truck':
            r['carried_drones']=[d['id'] for d in st.routes if d.get('carrier')==r['id'] and d['type']=='drone']
    e=st.evaluate()
    assert fleet(st)==row[prefix+'_fleet']
    if e.feasible:
        visits=Counter(n for r in st.routes if r['type']!='tractor' for n in r['path'][1:-1])
        assert visits==Counter(data.customers)
        assert not any(data.drone_only(n) for r in st.routes if r['type']=='truck' for n in r['path'][1:-1])
    if prefix=='initial':
        assert abs(row[prefix]-e.objective)<1e-7
    else:
        for k,v in e.to_dict().items():
            if k!='violations':
                assert isclose(v,row['final'][k],abs_tol=1e-7,rel_tol=0)
    return e


def load(complete=True):
    manifest=json.loads((OUT/'design.json').read_text())
    data={k:PDPTWInstance(p) for k,p in CASES.items()}
    records=[]
    starts={}
    for case,seed,arm in manifest['jobs']:
        path=OUT/f'{case}_{seed}_{arm}.json'
        if not path.exists() and not complete:
            continue
        r=json.loads(path.read_text())
        assert (r['case'],r['seed'],r['arm'])==(case,seed,arm)
        assert r['sha256']==manifest['inputs'][case]==digest(CASES[case])
        assert starts.setdefault(case,r['initial_routes'])==r['initial_routes']
        initial=recheck(data[case],r,'initial')
        final=recheck(data[case],r,'final')
        hist=r['history']
        assert len(hist)==r['rounds']==ROUNDS
        assert Counter(h['action'] for h in hist)==Counter(r['actions'])
        assert r['config']['remove_ratio']==(.05 if 'small' in ARMS[arm] else .20)
        cur=r['initial_fleet']
        costs=[initial.objective] if initial.feasible else []
        for h in hist:
            assert cur==h['before']
            if h['accepted']:
                cur=h['candidate']
            if h['candidate_feasible']:
                costs.append(h['candidate_objective'])
            assert not h['bundle'] or h['eligible']
        assert bool(costs)==final.feasible and (not costs or abs(min(costs)-final.objective)<1e-7)
        records.append(r)
    if complete:
        assert len(records)==len(CASES)*len(SEEDS)*len(ARMS)==len(set(tuple(x) for x in manifest['jobs']))
    return records


if __name__=='__main__':
    import sys
    print('checked:',len(load('--partial' not in sys.argv)))
