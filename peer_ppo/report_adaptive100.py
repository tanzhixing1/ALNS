"""Paired reports for adaptive100 and single-container probe."""
from statistics import mean, median
from itertools import product
from collections import Counter
from adaptive100 import CASES, SEEDS, ARMS, POLICIES, OUT, INPUT, HERE, digest, read, save, jobpath, check, PDPTWInstance
from layer_v23 import counts
from combined import op

EPS=1e-7
KEYS=list(product(CASES,SEEDS))
OPS=[op.DESTROY_NAMES,op.REPAIR_NAMES]


def value(r,t=100):
    return r['history'][t-1]['best_feasible_objective'] if t else r['initial']


def hubs(r,stage='final'):
    c=counts(r[stage+'_routes'])
    return '+'.join(str(c[h]) for h in [3,4])


def pieces(d,r,stage):
    parts=Counter()
    for route in r[stage+'_routes']:
        k=route['type']
        v=d.vehicles[k]
        parts[k+'_fixed']+=v.fixed_cost+(float(d.raw['parameters']['Trailer']['fixed fee']) if k=='tractor' else 0)
        path=route['path']
        parts[k+'_kmcost']+=v.distance_cost*sum(d.distance(k,x,y) for x,y in zip(path,path[1:]))
    parts['wait']=value(r,int(stage=='final')*100)-sum(parts.values())
    assert parts['wait']>=-EPS
    if stage=='final':
        assert abs(parts['wait']-r['final']['waiting_cost'])<EPS
    return dict(parts)


def verify(r):
    check(r)
    w=r['weights_at_51']
    scores=[Counter(),Counter()]
    draws=[Counter(),Counter()]
    best=prev=r['initial']
    for j,h in enumerate(r['history'],1):
        assert h['iteration']==j
        obj=h['candidate_objective']
        score=6 if obj<best-1e-9 else 3 if h['accepted'] and obj<prev-1e-9 else int(h['accepted'])
        if j<=50:
            for k,name in enumerate(h['action'].split('+')):
                scores[k][name]+=score
                draws[k][name]+=1
        if obj<best-1e-9:
            best=obj
        prev=h['current_objective']
    for k,ops in enumerate(OPS):
        for z,name in enumerate(ops):
            expected=.8+.2*scores[k][name]/draws[k][name] if draws[k][name] else 1.
            assert abs(expected-w[k][z])<1e-9


def group(rows):
    n=len(rows)
    details={}
    for t in [0,20,50,75,100]:
        details[t]=dict(cost=mean(value(r,t) for r in rows),
            pct=mean(100*(1-value(r,t)/value(r,0)) for r in rows),
            wins=sum(value(r,t)<value(r,0)-EPS for r in rows),
            cpu=mean(r['cpu'][str(t)] for r in rows) if t!=75 else None)
    before,after=[{k:mean(r[stage][k] for r in rows) for k in rows[0][stage]} for stage in ('start_parts','end_parts')]
    hist=[h for r in rows for h in r['history']]
    tail=[h for h in hist if h['iteration']>50]
    return dict(n=n,stages=details,extra=sum(value(r)<value(r,50)-EPS for r in rows),
        late_first=sum(value(r)<value(r,50)-EPS and value(r,50)>=r['initial']-EPS for r in rows),
        lower_vans=sum(r['final_fleet'][0]<r['initial_fleet'][0] for r in rows),
        lower_flights=sum(r['final_fleet'][1]<r['initial_fleet'][1] for r in rows),
        same_hubs=sum(hubs(r)==hubs(r,'initial') for r in rows),
        before=before,after=after,feasible=sum(h['candidate_feasible'] for h in hist),
        feasible_tail=sum(h['candidate_feasible'] for h in tail),
        worse=sum(h['worse'] for h in hist),accepted_worse=sum(h['accepted'] and h['worse'] for h in hist),
        more_vans=sum(h['candidate'][0]>r['initial_fleet'][0] for r in rows for h in r['history']),
        fewer_vans_ok=sum(h['candidate'][0]<r['initial_fleet'][0] and h['candidate_feasible'] for r in rows for h in r['history']),
        at_initial=sum(abs(h['candidate_objective']-r['initial'])<EPS for r in rows for h in r['history']),
        new_records=sum(value(r,t)<value(r,t-1)-EPS for r in rows for t in range(1,101)),
        new_tail=sum(value(r,t)<value(r,t-1)-EPS for r in rows for t in range(51,101)),
        route_diff=sum(r['initial_routes']!=r['final_routes'] for r in rows),
        cpu_median=median(r['cpu']['100'] for r in rows))

def paired(pairs):
    delta=[value(y)-value(x) for x,y in pairs]
    divergence=[next((j+1 for j in range(50,100)
                    if x['history'][j]['action']!=y['history'][j]['action']),None) for x,y in pairs]
    probs=[[[v/sum(w) for v in w] for w in x['weights_at_51']] for x,_ in pairs]
    avgp={name:mean(q[k][z] for q in probs) for k,names in enumerate(OPS) for z,name in enumerate(names)}
    return dict(w=sum(d>EPS for d in delta),l=sum(d<-EPS for d in delta),
                t=sum(abs(d)<=EPS for d in delta),saving=mean(delta),median=median(delta),
                changed=sum(d is not None for d in divergence),prob=avgp,
                maxshift=mean(max(abs(p-.25) for row in q for p in row) for q in probs),
                per_case={str(i):mean(value(y)-value(x) for x,y in pairs if x['job'][0]==i) for i in CASES})


def probe(data,runs):
    from combined import PDPTWState
    from copy import deepcopy
    cases=[]
    for i,d in data.items():
        rows=read(OUT/f'probe_{i}.json')
        ref=rows[0]
        assert len(rows)==11 and {r['cid'] for r in rows[1:]}==set(d.containers)
        assert ref['routes']==runs[i,7,'D','adaptive']['initial_routes']
        for r in rows:
            tmp=deepcopy(d)
            if r['cid']:
                box=tmp.containers[r['cid']]
                assert box['assigned_hub']==r['src']!=r['dst'] and r['dst'] in d.hubs
                assert r['port']==(box['origin'] in d.raw['ports_id'])
                box['assigned_hub']=r['dst']
            if 'routes' not in r:
                assert not r['ok']
                continue
            st=PDPTWState(tmp)
            st.penalty_wait_tractor=st.penalty_wait_truck=5/60
            st.routes=deepcopy(r['routes'])
            for tr in st.routes:
                if tr['type']=='truck':
                    tr['carried_drones']=[a['id'] for a in st.routes if a['type']=='drone' and a['carrier']==tr['id']]
            e=st.evaluate()
            assert e.feasible==r['ok'] and max(counts(st.routes).values())<=3
            if r['ok']:
                assert abs(e.objective-r['cost'])<EPS and st.served_nodes()==set(d.customers)
        good=[r for r in rows[1:] if r['ok']]
        def desc(rs):
            b=min([ref,*rs],key=lambda r:r['cost'])
            return dict(cid=b['cid'],cost=b['cost'],vans=b['vans'],port=b.get('port'),src=b.get('src'),dst=b.get('dst'),
                        better=sum(r['cost']<ref['cost']-EPS for r in rs),ok=len(rs))
        cases.append(dict(case=i,initial=ref['cost'],vans=ref['vans'],any=desc(good),
                          port=desc([r for r in good if r['port']]),n_port=sum(r['port'] for r in rows[1:]),
                          cpu=sum(r['cpu'] for r in rows[1:]),fixed_best=min(value(runs[i,s,a,'adaptive']) for s,a in product(SEEDS,ARMS))))
    return cases

def main():
    spec=read(OUT/'design.json')
    assert digest(HERE/'adaptive100.py')==spec['runner']
    from hybrid_v24 import plan
    plan()
    assert sorted(map(tuple,spec['jobs']))==sorted(product(CASES,SEEDS,ARMS,POLICIES))
    data={i:PDPTWInstance(INPUT/f'{i}.json') for i in CASES}
    runs={}
    for job in spec['jobs']:
        i,s,a,p=job
        r=read(jobpath(job))
        assert r['job']==job
        verify(r)
        r['start_parts']=pieces(data[i],r,'initial')
        r['end_parts']=pieces(data[i],r,'final')
        runs[tuple(job)]=r
    pairs={a:[tuple(runs[i,s,a,p] for p in POLICIES) for i,s in KEYS] for a in ARMS}
    for group_pairs in pairs.values():
        for x,y in group_pairs:
            assert x['history'][:50]==y['history'][:50] and x['weights_at_51']==y['weights_at_51']
            assert x['config']==y['config']
    summary={a:{p:group([runs[i,s,a,p] for i,s in KEYS]) for p in POLICIES} for a in ARMS}
    comp={a:paired(pairs[a]) for a in ARMS}
    hubs_test=probe(data,runs)
    save(OUT/'summary.json',dict(groups=summary,weights=comp,probe=hubs_test))
    lines=['固定仓 ALNS｜50客户 4—10号，种子 7/14/42。126次100轮，10进程；记录每个进程CPU秒，含读入和初解，不是串行墙钟。数据均复核。',
           '每组21次，初末可行均21/21。前50轮逐对轨迹相同，51—100轮自适应用第一次更新的权重，对照强制等概率。100轮末更新未用于抽样。',
           '各列为一次100轮运行的历史最佳可行成本，非不同降温周期下独立短跑。降幅为逐次百分比的均值。D=V2.3-D，B=V2.3-B，V24=综合版。',
           '版本 | 策略 | 初解 | 20 | 50 | 75 | 100 | 降幅% | 降本次数 | 50后进一步降本 | 50后首次降本 | 均CPU秒 | 可行候选/2100']
    for a in ARMS:
        for p in POLICIES:
            g=summary[a][p]
            last=g['stages'][100]
            costs=' | '.join(f"{v['cost']:.4f}" for v in g['stages'].values())
            lines.append(f"{a} | {p} | {costs} | {last['pct']:.4f} | {last['wins']} | {g['extra']} | {g['late_first']} | {last['cpu']:.2f} | {g['feasible']}")
    lines+=['','自适应相对等概率（正数=自适应省钱）｜成本胜/平/负 | 平均省 | 中位省 | 后50轮算子序列不同的组数 | 逐组最大概率偏移的平均值（百分点）']
    for a,m in comp.items():
        lines.append(f"{a} | {m['w']}/{m['t']}/{m['l']} | {m['saving']:.5f} | {m['median']:.5f} | {m['changed']}/21 | {100*m['maxshift']:.2f}")
        lines.append('平均抽取概率：'+'，'.join(f'{k}={100*v:.2f}%' for k,v in m['prob'].items()))
    lines+=['','版本 | 牵引车与挂车固定费 | 上游里程费 | 配送车固定费 | 配送车里程费 | 无人机任务固定费 | 飞行里程费 | 等待费']
    for a,key in [('初解','before'),*[(a,'after') for a in ARMS]]:
        g=summary['D' if a=='初解' else a]['adaptive'][key]
        lines.append(a+' | '+' | '.join(f'{g[k]:.4f}' for k in ['tractor_fixed','tractor_kmcost','truck_fixed','truck_kmcost','drone_fixed','drone_kmcost','wait']))
    lines+=['','离线逐箱换仓后重建初解，每例另保留不换选项，非V2.5迭代结果；固定仓最佳取三版自适应×三个种子最小值，预算不同。',
            '算例 | 原初解 | 初车数 | 固定仓100轮最佳 | 10次中可行/降本 | 离线最低 | 箱号 | 仓变化 | 末车数 | 仅港口箱最低(允许不换) | 枚举CPU秒']
    for c in hubs_test:
        b=c['any']
        lines.append(f"{c['case']} | {c['initial']:.3f} | {c['vans']} | {c['fixed_best']:.3f} | {b['ok']}/{b['better']} | {b['cost']:.3f} | {b['cid']} | {b['src']}→{b['dst']} | {b['vans']} | {c['port']['cost']:.3f} | {c['cpu']:.2f}")
    lines+=['','算例 | 种子 | 版本 | 初始 | 第20 | 第50 | 自适应100 | 等概率100 | 自适应省 | 初车→自适应末车 | CPU秒 自适应/等概率 | 首次抽取不同轮次']
    for i,s in KEYS:
        for a in ARMS:
            x,y=[runs[i,s,a,p] for p in POLICIES]
            first=next((t+1 for t in range(50,100) if x['history'][t]['action']!=y['history'][t]['action']),'—')
            lines.append(f"{i} | {s} | {a} | {x['initial']:.4f} | {value(x,20):.4f} | {value(x,50):.4f} | {value(x):.4f} | {value(y):.4f} | {value(y)-value(x):.4f} | {hubs(x,'initial')}→{hubs(x)} | {x['cpu']['100']:.2f}/{y['cpu']['100']:.2f} | {first}")
    (OUT/'results.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8-sig')
    print('verified 126 runs, 63 pairs, 7 baseline and 70 single-box probes')


if __name__=='__main__':
    main()
