"""Summarize complete matched runs, preserving individual case/seed detail."""
import json
from statistics import mean, median
from layer_ablation import OUT, CASES, SEEDS, ARMS, save
from verify_layer_v2 import load

def ratio(a,b):
    return a/b if b else None


def describe(rows, common):
    h=[t for r in rows for t in r['history']]
    good=[r for r in rows if (r['case'],r['seed']) in common]
    local=[t for t in h if t['action'].endswith('+local_greedy')]
    worse=[t for t in h if t['worse']]
    return dict(n=len(rows),seconds=mean(r['seconds'] for r in rows),
                median_seconds=median(r['seconds'] for r in rows),
                cost=mean(r['final']['objective'] for r in good) if good else None,
                final_ok=sum(r['final']['feasible'] for r in rows),common=len(good),
                improved=sum(r['final']['objective']<r['initial']-1e-7 for r in good),
                final_vans=mean(r['final_fleet'][0] for r in rows),
                final_drones=mean(r['final_fleet'][1] for r in rows),
                candidate_vans=mean(t['candidate'][0] for t in h),
                candidate_drones=mean(t['candidate'][1] for t in h),
                candidate_ok=sum(t['candidate_feasible'] for t in h),steps=len(h),
                local_grow=sum(t['candidate'][0]>t['before'][0] for t in local),
                local_n=len(local),accepted_worse=sum(t['accepted'] for t in worse),worse=len(worse),
                mean_removed=mean(t['removed'] for t in h),eligible=sum(t['eligible'] for t in h),
                active=sum(t['bundle'] for t in h),trials=sum(r['stats']['trials'] for r in rows),
                avoided=sum(r['events'].get('avoided_open',0) for r in rows))


def main():
    rows=load()
    arms=list(ARMS)
    by={(r['case'],r['seed'],r['arm']):r for r in rows}
    common={(c,s) for c in CASES for s in SEEDS if all(by[c,s,a]['final']['feasible'] for a in arms)}
    summary={}
    for size in ['20','50',*CASES]:
        summary[size]={a:describe([r for r in rows if r['arm']==a and
                         (r['case']==size or r['case'].split('_')[0]==size)],common) for a in arms}
    passed={}
    for a in arms:
        compared=[(summary[n][a],summary[n]['original']) for n in ('20','50')]
        passed[a]=dict(eligible=all(x['final_ok']>=y['final_ok'] and x['cost'] is not None
                                  and x['cost']<=y['cost']*1.005 for x,y in compared),
                       seconds=sum(r['seconds'] for r in rows if r['arm']==a))
    winner=min((a for a in arms if passed[a]['eligible']),key=lambda a:passed[a]['seconds'])
    pairs={}
    for n in ('20','50'):
        pairs[n]={}
        for a in arms:
            b=winner if a=='original' else 'full'
            matched=[(by[c,s,b],by[c,s,a]) for c in CASES if c.startswith(n+'_') for s in SEEDS]
            deltas=[x['final']['objective']-y['final']['objective'] for x,y in matched if (x['case'],x['seed']) in common]
            pairs[n][a]=dict(comparing=b,against=a,time_wins=sum(x['seconds']<y['seconds'] for x,y in matched),
                            delta_seconds=mean(x['seconds']-y['seconds'] for x,y in matched),
                            delta_cost=mean(deltas),cost_wins=sum(d<-1e-7 for d in deltas),cost_losses=sum(d>1e-7 for d in deltas))
    save(OUT/'summary.json',dict(chosen=winner,ranking=passed,groups=summary,pairs=pairs))
    print(winner,passed)
    for n in ('20','50'):
        print(n)
        for a,v in summary[n].items():
            print(a,' '.join(f'{k}={round(x,4)}' for k,x in v.items()))
    labels=dict(original='原版',full='四项全改',no_local='撤回局部修复',no_gate='撤回按需增强',
                no_sa='撤回温度调整',no_small='恢复20%删除')
    lines=['E-Layer | 原版与四项消融（每次20轮，种子7、14、42）',
           '总耗时最短且通过门槛：'+labels[winner],
           '门槛：两个规模各自的最终可行率不降，配对平均可行成本增幅均不超0.5%。',
           '20客户：合成混合取送；50客户：参数校准的归档纯配送。只在同规模内比较。',
           '计时为串行搜索墙钟秒数，包括初解构造与轻量记录，不含输入读取、结果导出及复核。',
           '原版比例20%，初温1000，降温系数0.9995。四项全改：同仓优先且开车前复查、',
           '初温为单车固定费/ln(5)并降至5%、删除5%、额外联合方案需至少2个无人机专属待修复客户。',
           '车辆为末端配送车；最终为返回解，候选为每轮修复后、接受前。可行性按整理版检查器。']
    for n,group in summary.items():
        lines+=['',n+'  版本 | 秒/次 | 可行成本 | 最终车/机 | 候选车/机 | 最终可行 | 候选可行 | 改善初解']
        for a,v in group.items():
            lines.append(f"{labels[a]} | {v['seconds']:.3f} | {v['cost']:.5f} | {v['final_vans']:.2f}/{v['final_drones']:.2f} | {v['candidate_vans']:.2f}/{v['candidate_drones']:.2f} | {v['final_ok']}/{v['n']} | {v['candidate_ok']}/{v['steps']} | {v['improved']}/{v['common']}")
    lines+=['','逐次结果：规模_算例 | 种子 | 版本 | 秒 | 初解 | 最终可行成本 | 最终车/机 | 候选可行轮数']
    for (c,s,a),r in sorted(by.items()):
        cost=round(r['final']['objective'],6) if r['final']['feasible'] else '不可行'
        lines.append(f"{c} | {s} | {labels[a]} | {r['seconds']:.4f} | {r['initial']:.6f} | {cost} | {r['final_fleet']} | {sum(t['candidate_feasible'] for t in r['history'])}")
    (OUT/'results.txt').write_text('\n'.join(lines),encoding='utf-8-sig')


if __name__=='__main__':
    main()
