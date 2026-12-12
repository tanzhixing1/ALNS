"""V2.6: V2.5 search, with exact local insertion scores and safe bundle rejection."""
import argparse
import heapq
import json
from unittest.mock import patch

import layer_mixed
import layer_v25
from combined import op
from evaluate26 import Scorer


def overloaded(data, seq):
    # At any cut, load = remaining deliveries + already collected pickups.
    # Adding stops never decreases this bound on the fixed subsequence.
    limit = data.vehicles['drone'].capacity + 1e-9
    load = sum(data.weights(n)[0] for n in seq)
    if load > limit:
        return True
    for n in seq:
        drop, collect = data.weights(n)
        load = load - drop + collect
        if load > limit:
            return True
    return False


def run(path, seed=7, rounds=100, interval=15, *, verify=False, screen=True, two_hubs=False):
    """Use the mixed or original two-hub runner. Use one solve at a time per process."""
    scorer = Scorer(verify)
    propose = layer_v25.proposals

    def screened(st, removed, span, stops):
        # active_run uses limit=3. Filter AFTER the same ranking, do not
        # promote a fourth proposal. Only feasible bundles can win this branch.
        for proposal in heapq.nsmallest(3, propose(st, removed, span, stops)):
            scorer.stats['bundles'] += 1
            if overloaded(st.data, proposal[-1]):
                scorer.stats['overloaded'] += 1
                continue
            yield proposal

    with (patch.object(op, '_candidate_cost', scorer.score),
          patch.object(layer_v25, 'proposals', screened if screen else propose)):
        runner = layer_v25 if two_hubs else layer_mixed
        result = runner.run(path, seed, 'V25', rounds, interval)
    result.update(variant='V26', acceleration=dict(scorer.stats))
    return result


if __name__ == '__main__':
    from cases_mixed import INPUT, CASES, SOURCE
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('index', type=int, choices=CASES)
    parser.add_argument('--seed', type=int, default=7)
    parser.add_argument('--rounds', type=int, default=100)
    parser.add_argument('--verify', action='store_true', help='also full-score every insertion')
    parser.add_argument('--no-screen', action='store_true', help='disable overload rejection')
    parser.add_argument('--two-hubs', action='store_true', help='original V2.5 delivery-only cases')
    args = parser.parse_args()
    result = run((SOURCE if args.two_hubs else INPUT)/f'{args.index}.json', args.seed, args.rounds,
                 verify=args.verify, screen=not args.no_screen, two_hubs=args.two_hubs)
    print(json.dumps({k:result[k] for k in ('variant','initial','final','seconds','acceleration')}, indent=2))
