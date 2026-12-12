"""E-Layer policy switches. Uses the unchanged V1 runner; run serially only."""
import argparse
import dataclasses
import json
import math
from collections import Counter
from unittest.mock import patch

import combined
from combined import op

FLAGS = frozenset(('local', 'sa', 'small', 'gate'))
ARMS = {'original': frozenset(), 'full': FLAGS,
        **{'no_'+f: FLAGS-{f} for f in sorted(FLAGS)}}


def fleet(st):
    counts = Counter(r['type'] for r in st.routes)
    return [counts['truck'], counts['drone']]


def local_repair(st, removed, rng, events):
    """Try a compatible carrier first. Compare all alternatives before opening a van."""
    for node in sorted(set(removed)-st.served_nodes()):
        required = st.data.required_hubs(node)
        ids = [r['id'] for r in st.routes if r['type']=='truck'
               and (not required or required=={r['path'][0]})]
        choice = rng.choice(ids) if ids else None
        action = op.insertion_options(st, node, local_truck=choice)[0][1]
        if len(ids)>1 and action.kind in ('new_truck', 'new_carrier'):
            events['local_fallback'] += 1
            action = op.insertion_options(st, node)[0][1]
            if action.kind not in ('new_truck', 'new_carrier'):
                events['avoided_open'] += 1
        op.apply_insertion(st, action)
    st.prune_empty_trucks()


def run(path, arm='full', seed=7, rounds=20, calibrated=False):
    flags = ARMS[arm]
    native = combined.solve
    records, events, extra = [], Counter(), {}

    def dispatch(data, algorithm, cfg):
        # combined.run installs its unchanged layer repair into the dispatcher's
        # globals. Capture it before entering the original search loop.
        layer = dispatch.__globals__['repair']
        env = native.__globals__
        build, destroy = env['build_initial_solution'], env['destroy']
        if 'sa' in flags:
            # One extra van: ~20% acceptance initially. Cool to 5% of initial T.
            t0 = data.vehicles['truck'].fixed_cost / -math.log(.2)
            cfg = dataclasses.replace(cfg, init_temp=t0, cooling=.05**(1/max(1, rounds-1)))
        if 'small' in flags:
            cfg = dataclasses.replace(cfg, remove_ratio=.05)
        extra['config'] = dataclasses.asdict(cfg)

        def start(d):
            st = build(d)
            extra['initial_fleet'] = fleet(st)
            extra['initial_routes'] = route_key(st)
            return st

        def remove(st, *args):
            records.append({'before':fleet(st)})
            return destroy(st, *args)

        def fix(st, removed, idx, rng):
            row = records[-1]
            row['eligible'] = idx==1 and len(removed)>=2
            # Only screen the expensive bundle trials. Keep drone-first repair.
            row['bundle'] = row['eligible'] and ('gate' not in flags or
                sum(data.drone_only(n) for n in removed)>=2)
            if idx==2 and 'local' in flags:
                local_repair(st, removed, rng, events)
            elif row['eligible'] and not row['bundle']:
                op.repair(st, removed, idx, rng)
            else:
                layer(st, removed, idx, rng)
            row['candidate'] = fleet(st)

        with patch.dict(env, build_initial_solution=start, destroy=remove, repair=fix):
            result = native(data, algorithm, cfg)
        assert len(result.history)==len(records)==rounds
        previous = result.initial_objective
        for r,h in zip(records, result.history):
            r.update(h)
            r['worse'] = h['candidate_objective']>previous+1e-8
            previous = h['current_objective']
        extra.update(history=records, events=dict(events), final_fleet=fleet(result.best),
                     final_routes=route_key(result.best))
        return result

    with patch.object(combined, 'solve', dispatch):
        answer = combined.run(path, rounds=rounds, seed=seed, mode='layer', calibrated=calibrated)
    return dict(answer, arm=arm, **extra)


def route_key(state):
    fields=('type','id','path','carrier','container','launch_node','recover_node')
    return [{k:list(r[k]) if k=='path' else r[k] for k in fields if k in r} for r in state.routes]


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('path')
    parser.add_argument('--arm',choices=ARMS,default='full')
    parser.add_argument('--seed',type=int,default=7)
    parser.add_argument('--rounds',type=int,default=20)
    parser.add_argument('--calibrated',action='store_true',help='Set wait fee to 5/60 on pre-calibrated inputs')
    print(json.dumps(run(**vars(parser.parse_args())),indent=2))
