"""Replay all initial, final and adopted solutions, with matched trajectory checks."""
from audit_v25 import close
from combined import PDPTWInstance
from replay_mixed import audit
from upstream_mixed import assign, assignment
from bench_mixed import path, read, digest, INPUT, OUT, ARMS, KEYS, design


def validate(job):
    i,s,a=job
    r=read(path(job))
    assert r['job']==list(job) and r['sha']==digest(INPUT/f'{i}.json')
    assert len(r['history'])==r['rounds']==100 and r['config']['seed']==s
    raw=PDPTWInstance(INPUT/f'{i}.json')
    start=assignment(raw)
    initial=audit(assign(raw,start),r['initial_routes'],r['initial'])
    current=start.copy()
    gain=0.
    accepted=0
    assert [ev['round'] for ev in r['swaps']] == (list(range(15, 101, 15)) if a=='V25' else [])
    seen=set()
    for event in r['swaps']:
        t=event['round']
        assert t%15==0 and len(event['tests'])<=2 and a=='V25'
        assert event['from_map']==current
        for test in event['tests']:
            c,h=test['box'],test['dst']
            assert h in raw.hubs and current[c]==test['src']!=h and (c,h) not in seen
            assert test['nodes']==sorted(raw.orders['delivery',oid].node for oid in raw.containers[c]['orders'])
            seen.add((c,h))
        prev=r['history'][t-2]['best_feasible_objective']
        close(event['before'],min(prev,event['ordinary']) if event['ordinary_ok'] else prev)
        close(event['after'],r['history'][t-1]['best_feasible_objective'])
        feasible=[f['cost'] for test in event['tests'] for f in test['feasible']]
        close(event['after'],min([event['before'],*feasible]))
        if event['chosen']:
            move=event['chosen']
            assert current[move['box']]==move['src']!=move['dst']
            assert event['after'] < event['before']-1e-7
            assert any(test['box']==move['box'] and test['dst']==move['dst']
                       and x['cost']==event['after'] and x['kind']==move['kind']
                       and x['affected']==move['affected'] for test in event['tests'] for x in test['feasible'])
            current[move['box']]=move['dst']
            assert current==event['destination']
            audit(assign(raw,current),event['routes'],event['after'])
            accepted+=1
            gain+=event['before']-event['after']
    assert current==r['destination']
    d=assign(raw,current)
    assert d.up==r['upstream']
    assert r['final']['feasible']
    cost=r['final']['objective']
    close(cost,min([r['initial']]+[h['candidate_objective'] for h in r['history'] if h['candidate_feasible']]))
    close(cost,r['history'][-1]['best_feasible_objective'])
    final=audit(d,r['final_routes'],cost)
    vans=[v for v in r['final_routes'] if v['type']=='truck']
    final['road_vans']=[sum(v['path'][0]==h and len(v['path'])>2 for v in vans) for h in raw.hubs]
    final['stationary']=len(vans)-sum(final['road_vans'])
    final['mixed_road_vans']=sum(all(any(d.weights(n)[k]>0 for n in v['path'][1:-1])
                                      for k in (0,1)) for v in vans)
    final['max_boxes_per_crew']=max((len(t['tasks']) for t in d.up['duties']),default=0)
    close(r['final']['waiting_cost'],d.up['time_fee'])
    assert initial['pickup_kg']==final['pickup_kg'] and final['delivery_kg']==initial['delivery_kg']
    return dict(candidate_ok=sum(t['candidate_feasible'] for t in r['history']),
                drones=r['final_fleet'][1],job=job,initial=initial,final=final,cpu=r['cpu'],wall=r['seconds'],
                checks=len(r['swaps']),tested=sum(len(x['tests']) for x in r['swaps']),
                possible=sum(bool(y['feasible']) for x in r['swaps'] for y in x['tests']),
                accepted=accepted,changed=sum(start[c]!=current[c] for c in start),gain=gain,
                cpu_swap=sum(e['cpu'] for e in r['swaps']))


def validate_all():
    spec = read(OUT/'design.json')
    assert spec == design()
    data = {tuple(j):validate(j) for j in spec['jobs']}
    assert len(data) == 63
    for k in KEYS:
        b, v, h = [read(path((*k, a))) for a in ARMS]
        for key in ('initial_routes', 'initial', 'config', 'sha'):
            assert b[key] == v[key] == h[key]
        first = next((m['round'] for m in h['swaps'] if m['chosen']), 101)
        assert b['history'][:first-1] == h['history'][:first-1]
        if first == 101:
            assert b['final_routes'] == h['final_routes']
    return data
