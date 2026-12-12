"""Generate auditable paired comparisons, no runs or result selection."""
from statistics import mean, median
from audit_mixed import validate_all
from bench_mixed import ARMS, KEYS, OUT, read, save, path, CASES, SEEDS

LABEL={'B':'V2.3-B','V24':'V2.4','V25':'V2.5'}


def display(v):
    return '+'.join(map(str,v))


def stats(rows):
    costs=[r['final']['cost'] for r in rows]
    return dict(n=len(rows),candidate_ok=sum(r['candidate_ok'] for r in rows),
                road_vans=mean(sum(r['final']['road_vans']) for r in rows),
                stationary=mean(r['final']['stationary'] for r in rows),
                mixed_road_vans=mean(r['final']['mixed_road_vans'] for r in rows),
                triple=sum(r['final']['max_boxes_per_crew']==3 for r in rows),
                hubs=[mean(r['final']['vans'][k] for r in rows) for k in range(3)],
                drones=mean(r['drones'] for r in rows),initial=mean(x['initial']['cost'] for x in rows),cost=mean(costs),
                cpu=mean(x['cpu'] for x in rows),wall=mean(x['wall'] for x in rows),
                median_cpu=median(x['cpu'] for x in rows),cpu_swap=mean(x['cpu_swap'] for x in rows),
                gain=mean(x['gain'] for x in rows),
                init_wins=sum(x['initial']['cost']>x['final']['cost']+1e-7 for x in rows),
                changes=sum(bool(x['changed']) for x in rows),
                vans=mean(sum(x['final']['vans']) for x in rows),
                **{k:sum(x[k] for x in rows) for k in ('checks','tested','possible','accepted','changed')},
                **{k:mean(x['final'][k] for x in rows) for k in ('up','truck','drone','jobs','crews','local','no_reuse','mixed_vans','pickup_kg','pickup_by_drone_kg','delivery_kg')})


def main():
    data=validate_all()
    summary={i:{a:stats([data[c,s,a] for c,s in KEYS if i in (0,c)]) for a in ARMS} for i in [0,*CASES]}
    comparisons={}
    for a in ARMS[:2]:
        pairs=[(data[*k,a],data[*k,'V25']) for k in KEYS]
        diffs=[x['final']['cost']-y['final']['cost'] for x,y in pairs]
        comparisons[a]=dict(win=sum(z>1e-7 for z in diffs),tie=sum(abs(z)<=1e-7 for z in diffs),
            loss=sum(z<-1e-7 for z in diffs),gain=mean(diffs),median=median(diffs),
            avg_pct=mean(100*(1-y['final']['cost']/x['final']['cost']) for x,y in pairs),
            faster=sum(x['cpu']>y['cpu'] for x,y in pairs),cpu_delta=mean(y['cpu']-x['cpu'] for x,y in pairs))
    events=[ev for k in KEYS for ev in read(path((*k,'V25')))['swaps']]
    buckets={}
    for t in range(15,101,15):
        group=[e for e in events if e['round']==t]
        buckets[t]=dict(accepted=sum(bool(e['chosen']) for e in group),
                        gain=sum(e['before']-e['after'] for e in group),cpu=sum(e['cpu'] for e in group))
    save(OUT/'summary.json',dict(groups=summary,swaps=buckets,comparisons=comparisons,detail=list(data.values())))
    lines=['三仓混合取送｜50客户10箱，4—10号派生场景，种子7、14、42。三版共63次、每次100轮。每版21/21通过复核，初解完全相同。',
           'B、V2.4 是原策略接入统一新上游后的对照，并非旧报告原价。9进程并行，CPU为单次处理器用时，含读入、初解、搜索；墙钟为并行环境下搜索实际秒数（含初解）。',
           '每例17纯送+17纯取+16同点先送后取。取货到仓截止，不含出口回港。车数按仓3+仓4+仓55，车组为一辆牵引车配一辆挂车。成本含启用费、里程费和上游仓内停留费，不另收挂车费和配送车等待费。',
           '下列三元组均按种子7/14/42排序。均值按独立运行统计，车组和实际转运箱数允许出现均值小数。','',
           '算例 | 版本 | 初成本 | 末成本 | CPU秒 | 墙钟秒 | 车组均数 | 末端车数（逐种子） | 降本次数 | 接受换仓次数']
    for i,d in summary.items():
        for a,g in d.items():
            vans=' / '.join(display(data[i,s,a]['final']['vans']) for s in SEEDS) if i else '均值 %.3f'%g['vans']
            lines.append(f"{i or '全部'} | {LABEL[a]} | {g['initial']:.3f} | {g['cost']:.3f} | {g['cpu']:.2f} | {g['wall']:.2f} | {g['crews']:.2f} | {vans} | {g['init_wins']}/{g['n']} | {g['accepted']}")
    lines+=['','V2.5 相对同种子对照 | 成本胜/平/负 | 平均节约 | 节约中位数 | 平均配对降幅% | CPU秒差']
    for a,r in comparisons.items():
        lines.append(f"对 {LABEL[a]} | {r['win']}/{r['tie']}/{r['loss']} | {r['gain']:.3f} | {r['median']:.3f} | {r['avg_pct']:.3f} | {r['cpu_delta']:+.2f}")
    lines+=['','版本 | 上游 | 配送车 | 无人机 | 转运箱数 | 同仓箱数 | 车组 | 假设同分仓不复用的上游费用（仅静态重算，不是独立搜索）']
    for a,g in summary[0].items():
        lines.append(LABEL[a]+' | '+' | '.join(f'{g[k]:.3f}' for k in ('up','truck','drone','jobs','local','crews','no_reuse')))
    lines+=['','车数含仓内无人机载车；出车只计实际行驶的配送车；混合车含随车无人机，混合出车仅统计车自己既送又取。','逐次：算例 | 种子 | 版本 | 成本 | CPU | 车数 | 车组/转运箱 | 试箱仓组合/可行/采用 | 直接节约 | 换仓CPU | 换仓事件（轮:箱:仓→仓） | 三仓取回kg | 无人机取kg | 混合车数 | 可行轮数 | 出车 | 混合出车']
    for i,s in KEYS:
        for a in ARMS:
            r=data[i,s,a]
            f=r['final']
            events=' '.join(f"{e['round']}:{m['box']}:{m['src']}→{m['dst']}" for e in read(path(r['job']))['swaps'] if (m:=e['chosen']))
            lines.append(f"{i} | {s} | {LABEL[a]} | {f['cost']:.4f} | {r['cpu']:.2f} | {display(f['vans'])} | {f['crews']}/{f['jobs']} | {r['tested']}/{r['possible']}/{r['accepted']} | {r['gain']:.3f} | {r['cpu_swap']:.2f} | {events} | {display(f['pickup_by_hub'])} | {f['pickup_by_drone_kg']} | {f['mixed_vans']} | {r['candidate_ok']}")
            lines[-1] += f" | {display(f['road_vans'])} | {f['mixed_road_vans']}"
    lines+=['','直接节约：换仓候选相对当轮换仓前历史最佳可行成本的降幅之和。跨版本净节约另计，二者不可相加。']
    lines+=['','轮 | 21次运行合计采纳 | 直接节约合计 | 换仓CPU合计']
    for t,g in buckets.items():
        lines.append(f"{t} | {g['accepted']} | {g['gain']:.3f} | {g['cpu']:.2f}")
    (OUT/'results.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8-sig')
    print(summary[0],comparisons)


if __name__=='__main__':
    main()
