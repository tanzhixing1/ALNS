"""Recheck every saved route and report fully paired results, including failures."""
from collections import Counter
from statistics import mean, median
from itertools import product
from hybrid_v24 import plan, read
from bench_v24 import OUT, INPUT, SEEDS, CASES, ARMS, ROUNDS, validate, digest, save

LABEL={'control':'原推荐','cap':'V2.3-D','cap_cool':'V2.3-B','hybrid':'V2.4'}
KEYS=list(product(CASES,SEEDS))
ALL=list(LABEL)


def load():
    jobs=read(OUT/'design.json')['jobs']+plan()
    assert sorted(map(tuple,jobs))==sorted(product((1,2),CASES,SEEDS,ALL))
    runs={}
    for rep,i,s,a in jobs:
        r=read(OUT/f'r{rep}_{i}_{s}_{a}.json')
        assert (rep,i,s,a)==tuple(r[k] for k in ('repetition','index','seed','variant'))
        assert r['sha256']==digest(INPUT/f'{i}.json')
        assert validate(r.copy())==r
        assert r['config']['max_iter']==ROUNDS and r['seconds']>0
        assert r['seed']==r['config']['seed']
        assert Counter(h['action'] for h in r['history'])==Counter(r['actions'])
        if rep==1:
            runs[i,s,a]=r
        else:
            prev=runs[i,s,a]
            times={'seconds','cpu_including_load','repetition'}
            assert all(prev[k]==v for k,v in r.items() if k not in times)
            prev['wall']=[prev['seconds'],r['seconds']]
            prev['cpu']=[prev['cpu_including_load'],r['cpu_including_load']]
            prev['avg']=mean(prev['wall'])
    for i,s in KEYS:
        d=runs[i,s,'cap']
        for a in ALL:
            r=runs[i,s,a]
            if a!='control':
                assert d['initial_routes']==r['initial_routes']
            if a=='hybrid':
                assert r['config']==runs[i,s,'cap_cool']['config']
                stale=0
                best=r['initial'] if r['initial_ok'] else float('inf')
                for h in r['history']:
                    assert h['stale_before']==stale
                    if h['candidate_feasible'] and h['candidate_objective']<best-1e-9:
                        best=h['candidate_objective']
                        stale=0
                    else:
                        stale+=1
                assert sum(h['ratio']==.20 for h in r['history'])==r['events'].get('large_moves',0)
    return runs


def avg(xs):
    xs=list(xs)
    return mean(xs) if xs else None


def fmt(x):
    return '—' if x is None else f'{x:.3f}'


def fleet(h):
    return '+'.join(map(str,h))


def mix(rows,k):
    c=Counter(fleet(r[k+'_hubs']) for r in rows)
    return ', '.join(f'{h}×{n}' for h,n in sorted(c.items()))


def describe(rows,common):
    eligible=[r for r in rows if r['improved'] is not None]
    ok=[r for r in rows if r['final_ok']]
    return dict(n=len(rows),ok=len(ok),initial_ok=sum(r['initial_ok'] for r in rows),
        restored=sum(not r['initial_ok'] for r in ok),feasible_cost=avg(r['cost'] for r in ok),
        common_cost=avg(r['cost'] for r in rows if (r['index'],r['seed']) in common),
        cost0=avg(r['initial'] for r in eligible),improved=sum(r['improved'] for r in eligible),
        eligible=len(eligible),gain_pct=avg(100*(1-r['cost']/r['initial']) for r in eligible),
        initial=mix(rows,'initial'),final=mix(rows,'final'),
        trucks=avg(sum(r['final_hubs']) for r in ok),
        wall=mean(r['avg'] for r in rows),median=median(r['avg'] for r in rows),
        cpu=mean(mean(r['cpu']) for r in rows),
        repeats=[mean(r['wall'][j] for r in rows) for j in (0,1)],
        events=dict(sum((Counter(r['events']) for r in rows),Counter())),
        trials=dict(sum((Counter(r['stats']) for r in rows),Counter())),
        bundled=sum(h['bundle'] for r in rows for h in r['history']))


def rank(runs,groups,arms):
    top=max(groups[a]['ok'] for a in arms)
    tied=[a for a in arms if groups[a]['ok']==top]
    common=[k for k in KEYS if all(runs[*k,a]['final_ok'] for a in tied)]
    costs={a:avg(runs[*k,a]['cost'] for k in common) for a in tied}
    if not common:
        return dict(winner=None)
    shortlist=[a for a,v in costs.items() if v<=min(costs.values())*1.005]
    return dict(winner=min(shortlist,key=lambda a:groups[a]['wall']),costs=costs,
                common=len(common),shortlist=shortlist)


def compare(runs,a,b):
    pairs=[(runs[*k,a],runs[*k,b]) for k in KEYS]
    diffs=[x['cost']-y['cost'] for x,y in pairs if x['final_ok'] and y['final_ok']]
    return dict(common=len(diffs),wins=sum(d<-1e-7 for d in diffs),losses=sum(d>1e-7 for d in diffs),
                delta=avg(diffs),faster=sum(x['avg']<y['avg'] for x,y in pairs),
                delta_s=mean(x['avg']-y['avg'] for x,y in pairs),
                identical=sum(x['final_routes']==y['final_routes'] for x,y in pairs),
                same_start=sum(x['initial_routes']==y['initial_routes'] for x,y in pairs))


def main():
    runs=load()
    common=[k for k in KEYS if all(runs[*k,a]['final_ok'] for a in ALL)]
    groups={i:{a:describe([runs[c,s,a] for c,s in KEYS if i in (0,c)],common)
               for a in ALL} for i in [0,*CASES]}
    total=groups[0]
    ranks={n:rank(runs,total,arms) for n,arms in [('three',ARMS),('all',ALL),('bounded',ALL[1:])]}
    pairs={a+' vs '+b:compare(runs,a,b) for j,a in enumerate(ALL) for b in ALL[:j]}
    print(total,ranks,pairs,sep='\n')
    save(OUT/'summary.json',dict(groups=groups,ranking=ranks,pairs=pairs,common=common))
    lines=['V2.4 固定仓验证｜50 客户 4—10 号｜仓 3 + 仓 4',
        '7 个纯配送算例 × 种子 7、14、42 × 4 版本 × 2 次，串行；每次含构造初解和 20 轮搜索。',
        '重复只计时，84 对轨迹与结果均已核对。前三版交错，追加版 V2.4 单独一批；各批第二遍倒序。',
        '实际秒数不含输入读取、事后复核和导出；CPU 秒数含输入读取及求解包装，辅助判断机器负载。',
        '初末解按整理版评价器重新构造核算，额外核对固定仓、客户覆盖及每仓最多 3 辆；并非全部论文约束证明。',
        '初解不合规时，修到合规单列，不算降本。成本只含合规解；共同成本只比较四版都合规的配对。',
        '原推荐没有内置限车，返回解按同一上限复查。三种限车版初始路线逐一相同。',
        '选择：先看合规数；并列者在共同合规配对上均值距最低成本 0.5% 以内，选整体平均实际秒数最短的。',
        '三版 / 四版 / 仅限车版：'+' / '.join(LABEL.get(v['winner'],'无共同样本') for v in ranks.values()),
        '', '版本 | 第一遍均秒 | 第二遍均秒 | 两次均秒 | 配对均秒的中位数 | CPU均秒 | 可行解平均车数']
    for a,g in total.items():
        lines.append(' | '.join([LABEL[a],*map(fmt,[*g['repeats'],g['wall'],g['median'],g['cpu'],g['trucks']])]))
    lines+=['','算例 | 版本 | 合规初解→终解数/总数 | 初车数 | 末车数 | 合规成本 | 共同成本 | 均秒 | 降本/可比 | 均降幅% | 修至合规']
    for i,group in groups.items():
        for a,g in group.items():
            lines.append(f"{i or '总'} | {LABEL[a]} | {g['initial_ok']}→{g['ok']}/{g['n']} | {g['initial']} | {g['final']} | {fmt(g['feasible_cost'])} | {fmt(g['common_cost'])} | {fmt(g['wall'])} | {g['improved']}/{g['eligible']} | {fmt(g['gain_pct'])} | {g['restored']}")

    lines+=['','前者 vs 后者 | 初解相同数 | 成本胜/平/负 | 平均成本差 | 较快配对数 | 平均秒差 | 终解路线相同数']
    for name,x in pairs.items():
        title=' vs '.join(LABEL[a] for a in name.split(' vs '))
        lines.append(f"{title} | {x['same_start']} | {x['wins']}/{x['common']-x['wins']-x['losses']}/{x['losses']} | {fmt(x['delta'])} | {x['faster']}/21 | {fmt(x['delta_s'])} | {x['identical']}")
    lines+=['','V2.4 触发数（仅首遍）: '+str(total['hybrid']['events']),
            '各版本联合试插次数/可行/替换当轮方案次数（不等于最终降本）']
    for a,g in total.items():
        lines.append(LABEL[a]+' : '+' / '.join(str(g['trials'].get(k,0)) for k in ['trials','feasible','wins']))
    lines+=['','逐次（— 为不合规或不适用）：算例 | 种子 | 版本 | 初车→末车 | 初成本 | 末成本 | 降本% | 秒1 | 秒2 | CPU1 | CPU2 | 初/末问题']
    for i,s in KEYS:
        for a in ALL:
            r=runs[i,s,a]
            start=r['initial'] if r['initial_ok'] else None
            gain=100*(1-r['cost']/start) if r['improved'] is not None else None
            issues='/'.join(','.join(r[k+'_issues']) or '无' for k in ['initial','final'])
            lines.append(' | '.join([str(i),str(s),LABEL[a],fleet(r['initial_hubs'])+'→'+fleet(r['final_hubs']),
                                     *map(fmt,[start,r['cost'],gain,*r['wall'],*r['cpu']]),issues]))
    (OUT/'results.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8-sig')


if __name__=='__main__':
    main()
