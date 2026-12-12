import json,statistics as st
from collections import Counter
from pathlib import Path
out=Path(__file__).parent/'layer_trace'
xs=[json.loads(f.read_text()) for f in out.glob('[25]0_*_*_layer.json')]
print('runs',len(xs))
def avg(a): return round(st.mean(a),5)
def stats(rows):
    feasible=[r for r in rows if r['candidate_feasible']]
    return dict(N=len(rows),ok=len(feasible),change=sum(r['candidate']['routes']!=r['before'] for r in rows),
        same_init=sum(r['same'] for r in rows),accepted_changes=sum(r['accepted'] and r['candidate']['routes']!=r['before'] for r in rows),
        worse_accepted=sum(r['accepted'] and r['worse'] for r in rows),worse=sum(r['worse'] for r in rows),
        violations=dict(Counter(k for r in rows for k in r['candidate']['violations'])),
        fixed_up=sum(r['df']>1e-7 for r in feasible),fixed_down=sum(r['df']< -1e-7 for r in feasible),
        same_fixed_longer=sum(abs(r['df'])<1e-7 and r['dd']>1e-7 for r in feasible),
        cheaper=sum(r['delta']< -1e-7 for r in feasible),mean_removed=avg(r['removed'] for r in rows),
        destroy=round(sum(r['destroy_s'] for r in rows),3),repair=round(sum(r['repair_s'] for r in rows),3))
report={}
for n in (20,50):
    group=[x for x in xs if x['n']==n]
    if not group:continue
    b=group[0]['rows'][0]['candidate']
    print(n,[(k,round(b[k],5)) for k in ('fixed','distance','waiting_cost','trucks','drones','objective')])
    allrows=[]
    for x in group:
        assert x['rows'][0]['candidate']['routes']==b['routes']
        prev=b['objective']
        for r in x['rows'][1:]:
            c=r['candidate']
            r.update(same=c['routes']==b['routes'],df=c['fixed']-b['fixed'],dd=c['distance']-b['distance'],
                     delta=c['objective']-b['objective'],worse=c['objective']>prev+1e-7)
            prev=r['current_objective']
            allrows.append(r)
    ops={k:stats([r for r in allrows if r['action'].endswith('+'+k)]) for k in set(r['action'].split('+')[1] for r in allrows)}
    report[n]=dict(initial={k:v for k,v in b.items() if k!='routes'},overall=stats(allrows),ops=ops,ratios={})
    print(stats(allrows))
    for k,v in ops.items():print(k,v['ok'],v['N'],v['repair'],v['cheaper'])
    for p in (5,10,15,20):
        gg=[x for x in group if x['p']==p]
        if not gg:continue
        part=report[n]['ratios'][p]={}
        for t in (10,20,40):
            rows=[r for x in gg for r in x['rows'][1:t+1]]
            best=[min((r['candidate'] for r in x['rows'][:t+1] if r['candidate']['feasible']),key=lambda c:c['objective']) for x in gg]
            part[t]=dict(stats(rows),seconds=avg(x['rows'][t]['seconds'] for x in gg),
                         **{k:avg(r[k] for r in best) for k in ['fixed','distance','waiting_cost','objective']},
                         improve=sum(c['objective']<b['objective']-1e-7 for c in best))
        print(p,[(v['seconds'],v['objective'],v['ok'],v['improve']) for v in part.values()],part[40]['same_init'],part[40]['change'],part[40]['mean_removed'])
if len(xs)==24:(out/'summary.json').write_text(json.dumps(report,indent=2))
