"""Paired comparisons under a common, independently recounted hub limit."""
from collections import Counter
import json
from statistics import mean,median
from bench_v23 import OUT,CASES,SEEDS,ARMS,check,save

def report():
    design=json.loads((OUT/'design.json').read_text())
    rows={}
    for case,seed,a in design['jobs']:
        r=check(json.loads((OUT/f'{case}_{seed}_{a}.json').read_text()))
        assert (r['case'],r['seed'],r['variant'])==(case,seed,a)
        rows[case,seed,a]=r
    assert len(rows)==54
    keys=[(c,s) for c in CASES for s in SEEDS]
    for c,s in keys:
        assert rows[c,s,'cap']['initial_routes']==rows[c,s,'cap_cool']['initial_routes']
    names={'control':'旧推荐版','cap':'限车原温','cap_cool':'限车降温'}
    def hubs(r,stage='final'):
        return '+'.join(map(str,r[stage+'_hubs']))
    def cost(r):
        return r['final']['objective']
    summary={}
    lines=['V2.3 | 固定分仓，两档均按每仓最多3辆配送车复核。20客户为扩展口径。',
           '20：701–703，混合取送；50：1–3，校准归档纯配送。种子7/14/42，20轮。每算例3次。',
           '仓序：20为仓3；50为仓3+仓4。计时含初解和搜索，不含文件读取与事后复核。',
           '可行成本只汇总该组通过复核的解。共同成本仅用三组同时可行配对。超限目标只供查错。',
           '限车原温沿用旧推荐的5%删除、同仓局部修复、按需增强及原退火；限车降温只另换温度。',
           '限车还在满仓时允许同车仓发仓收。所有已分配集装箱保持原仓。']
    for group in ['20','50',*CASES]:
        selected=[k for k in keys if k[0]==group or k[0].startswith(group+'_')]
        paired=[k for k in selected if all(rows[*k,a]['final_ok'] for a in ARMS)]
        summary[group]={}
        lines+=['',group+' | 版本 | 可行数 | 平均可行成本 | 共同可行成本 | 秒/次 | 中位秒 | 初解可行数 | 各仓车数×次数']
        for a in ARMS:
            rr=[rows[*k,a] for k in selected]
            good=[r for r in rr if r['final_ok']]
            x=dict(n=len(rr),ok=len(good),initial_ok=sum(r['initial_ok'] for r in rr),
                   mean_cost=mean(map(cost,good)) if good else None,paired_n=len(paired),
                   paired_cost=mean(cost(rows[*k,a]) for k in paired) if paired else None,
                   seconds=mean(r['seconds'] for r in rr),median=median(r['seconds'] for r in rr),
                   fleets=dict(Counter(map(hubs,rr))),drones=mean(r['final_fleet'][1] for r in rr),
                   improved=sum(r['initial_ok'] and cost(r)<r['initial']-1e-7 for r in good))
            summary[group][a]=x
            fmt=lambda f:'—' if f is None else f'{f:.4f}'
            lines.append(f"{names[a]} | {x['ok']}/{x['n']} | {fmt(x['mean_cost'])} | {fmt(x['paired_cost'])} | {x['seconds']:.3f} | {x['median']:.3f} | {x['initial_ok']} | {x['fleets']}")
        for a in ARMS[1:]:
            common=[k for k in selected if rows[*k,a]['final_ok'] and rows[*k,'control']['final_ok']]
            diff=[cost(rows[*k,a])-cost(rows[*k,'control']) for k in common]
            summary[group][a].update(faster=sum(rows[*k,a]['seconds']<rows[*k,'control']['seconds'] for k in selected),
                wins=sum(d< -1e-7 for d in diff),losses=sum(d>1e-7 for d in diff))
    lines+=['','算例 | 种子 | 版本 | 初解车 | 初解目标 | 最终车 | 机 | 复核 | 返回目标 | 秒']
    for (case,seed,a),r in sorted(rows.items()):
        lines.append(f"{case} | {seed} | {names[a]} | {hubs(r,'initial')} | {r['initial']:.5f} | {hubs(r)} | {r['final_fleet'][1]} | {'通过' if r['final_ok'] else '未通过'} | {cost(r):.5f} | {r['seconds']:.4f}")
    save(OUT/'summary.json',summary)
    (OUT/'results.txt').write_text('\n'.join(lines),encoding='utf-8-sig')
    print('\n'.join(lines[:46]))

if __name__=='__main__':
    report()
