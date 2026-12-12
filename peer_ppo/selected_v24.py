"""Run one fixed-hub preset on a frozen 50-customer validation case."""
import argparse
import json
from bench_v24 import CASES, OUT, INPUT, ROUNDS, digest, validate, run
from layer_v24 import run as hybrid


def solve_case(index, seed, preset):
    spec=json.loads((OUT/'design.json').read_text(encoding='utf8'))
    src=INPUT/f'{index}.json'
    fingerprint=digest(src)
    if fingerprint!=spec['inputs'][str(index)]['input']:
        raise ValueError('calibrated validation input changed')
    variant={'D':'cap','B':'cap_cool','hybrid':'hybrid'}[preset]
    if preset=='hybrid':
        result=hybrid(src,seed=seed,rounds=ROUNDS,calibrated=True)
    else:
        result=run(src,'full' if preset=='B' else 'no_sa',seed,ROUNDS,True)
    result.update(variant=variant,index=index,case=f'50_{index}',sha256=fingerprint)
    return validate(result)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('index',type=int,choices=CASES)
    p.add_argument('--seed',default=7,type=int)
    p.add_argument('--preset',choices=['D','B','hybrid'],default='D')
    p.add_argument('--full',action='store_true',help='include routes and iteration log')
    args=p.parse_args()
    r=solve_case(args.index,args.seed,args.preset)
    fields=('case','seed','variant','rounds','seconds','initial_hubs','final_hubs','initial_ok',
            'final_ok','initial','cost','improved','events','stats','initial_issues','final_issues')
    print(json.dumps(r if args.full else {k:r[k] for k in fields},indent=2))
