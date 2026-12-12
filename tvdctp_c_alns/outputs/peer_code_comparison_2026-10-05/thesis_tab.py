from pathlib import Path
import json,statistics as st
p=Path(__file__).parent
rows=json.loads((p/'thesis_four.json').read_text())
assert len({(r['seed'],r['mode']) for r in rows})==len(rows)==32
lines=['# 同初解四种无人机候选策略','', '固定20客户、2箱。初解由整理版原生构造，保留已有飞行插入；两辆同仓货车可用，初始只启用一辆，三台物理无人机，每台最多一段飞行，均从第一辆车起飞。公共评价器执行时序、载荷、能耗、覆盖与高层等检查。共同目标为可行运输费用，本实验未另计末端等待费用。','',
'普通修复一次移除两客户，遍历完整重插组合，保留锚点。各组始终允许地面插入及向已有飞行插单个客户；区别是新建飞行时的回收范围，以及是否可一次新建双客户任务。按需规则为连续4轮未改善历史最好后开放宽邻域，改善后恢复。Full指本实验两客户修复范围内每轮开放全部策略。按精确运输成本排序，遇到首个经统一检查器验证可行的方案即可停止检查。未改变两个生产项目的默认实现。','',
'|种子|策略|轮数|最好成本|可行|搜索秒|有可行修复的轮数|宽邻域轮数|含跨车的候选数|接受后含跨车的轮数|','|---|---|---:|---:|---|---:|---:|---:|---:|---:|']
for r in sorted(rows,key=lambda x:(x['seed'],x['mode'])):
 c=r['counts'];assert r['feasible'] and r['rounds']==20
 lines.append(f"|{r['seed']}|{r['mode']}|20|{r['cost']:.6f}|是|{r['time']:.3f}|{c.get('valid_rounds',0)}|{c['wide']}|{c.get('cross_candidates',0)}|{c.get('accepted_cross_rounds',0)}|")
for mode in ['adj','same','demand','full']:
 rr=[r for r in rows if r['mode']==mode]
 print(mode,st.mean(r['cost'] for r in rr),st.median(r['time'] for r in rr),*[sum(r['counts'].get(k,0) for r in rr) for k in ['valid_rounds','wide','generated','cross_candidates','accepted_cross_rounds']])
print([(r['seed'],r['cost']) for r in rows if r['mode']=='same'])
(p/'thesis_four_results.md').write_text('\n'.join(lines),encoding='utf8')
