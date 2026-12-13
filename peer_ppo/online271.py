"""V2.7.1 online reuse. No change to ranking, cooldown or search budget."""
from unittest.mock import patch
import heapq
import evaluate26
import online_v27 as base
from combined import op
from layer_v25 import proposals


def occupied(path, flights):
    used=[0]*(len(path)-1)
    for f in flights:
        end=len(path)-1 if f[-1]==path[0] else path.index(f[-1])
        for i in range(path.index(f[0]),end):
            used[i]+=1
    return used


def run(src,seed=7,rounds=100,limit=3):
    # All committed insertions (also inside greedy repair) use apply_insertion.
    # A new partial state or an assignment change invalidates that batch too.
    original=op.apply_insertion
    signature=evaluate26._signature
    owner=key=view=None
    skips=hits=0

    def insert(st,a):
        nonlocal owner
        owner=None
        return original(st,a)

    def batch(st):
        nonlocal owner,key,view,hits
        if owner is not st or view is not st.data:
            owner,view,key=st,st.data,signature(st)
        else:
            hits+=1
        return key

    def shortlist(st,removed,span,stops):
        nonlocal skips
        # Only the original first three are eligible. The residual greedy repair
        # only inserts nodes, so existing anchor order and overlaps cannot disappear.
        for proposal in heapq.nsmallest(3,proposals(st,removed,span,stops)):
            _,vid,a,b,seq=proposal
            path=st.truck(vid)['path']
            flights=[f['path'] for f in st.routes if f.get('carrier')==vid]
            flights.append([a,*seq,b])
            if max(occupied(path,flights))>st.data.max_drones_per_truck:
                skips+=1
                continue
            yield proposal

    with (patch.object(op,'apply_insertion',insert),
          patch.object(evaluate26,'_signature',batch),
          patch.object(base.layer_v25,'proposals',shortlist)):
        r=base.run(src,seed,rounds,limit)
    r['acceleration'].update(overlap_skips=skips,signature_hits=hits)
    r['variant']='V271_online'
    return r
