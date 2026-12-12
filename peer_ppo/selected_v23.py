"""Speed-first presets for the six benchmark inputs only; 20 rounds, fixed hubs."""
import argparse
import json
from bench_v23 import CASES, run, ROUNDS, check, digest

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case',choices=CASES)
    parser.add_argument('--seed',type=int,default=7)
    args=parser.parse_args()
    path=CASES[args.case]
    large=args.case.startswith('50_')
    r=run(path,'full' if large else 'no_sa',args.seed,ROUNDS,large)
    r.update(case=args.case,variant='cap_cool' if large else 'cap',sha256=digest(path))
    check(r)
    print(json.dumps({k:r[k] for k in ('case','arm','seed','rounds','initial_hubs','final_hubs',
                     'final_fleet','final_ok','seconds','initial','final')},indent=2))
