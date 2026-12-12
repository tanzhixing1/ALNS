"""Build the experiment report from saved measurements. Fail on missing runs."""
import json,statistics
from pathlib import Path
P=Path(__file__).parent
def read(n):return json.loads((P/(n+'.json')).read_text(encoding='utf8'))
def med(xs):return statistics.median(xs)
lines=['# 实验 B · 20 客户、2 箱、20 轮','',
'实例固定为数据种子42。搜索种子42、7、14。所有成本均取最终可行最好解。原生两版模型和初解不同，只在各自实现内部比较质量。多进程实验可能争用CPU，秒数用于定位量级，不能作为发表级速度比。','',
'## 原生搜索的候选消融','',
'每格为耗时秒 / 成本。我们的限制作用于普通修复生成器，初解和级联机制保留。相邻规则沿用原生成器的同节点过滤。种子间的算子选择会受搜索结果影响。师弟的搜索阶段关闭与全程关闭分别测试。','',
'|变体|42|7|14|','|---|---:|---:|---:|']
for m,label in [('adj','我们·单客户同车相邻'),('same','我们·单客户同车任意位置'),('single','我们·单客户可跨车'),('multi_same','我们·多客户同车'),('full','我们·Full'),('peer','整理版·完整'),('peer_searchonly','整理版·仅搜索关闭已有飞行插入'),('peer_noexisting','整理版·全程关闭已有飞行插入')]:
 row=[label]
 for i in [42,7,14]:
  x=read(f'B_{m}_{i}');assert x['iterations']==20 and x['feasible']
  row.append(f"{x['elapsed_seconds']:.2f} / {x['objective']:.2f}")
 lines.append('| '+' | '.join(row)+' |')
lines+=['','## 共同支持的车机联合搜索','',
'两版共用整理版的动作表示、相同初解、相同随机流、共同约束。仓库、上游及一台货车三台无人机固定。车内位置和无人机路线共同变化，每四轮拆除一条飞行任务，其余轮次随机或按距离移除。允许新建同车相邻弧飞行，另做允许已有飞行插入的实验。贪心/Regret选择使用一致的运输成本。先计算两检查器的可行交集并核对可行候选费用，再分别用每个评价器独立运行20轮，断言逐轮轨迹和计数相同。共享可行表不包含费用。每次重建我们的状态，计入适配时间，评价计时单列。没有将旧版的错误能耗约束引入共同可行域。','',
'|种子|已有飞行插入|总候选|地面 / 新飞行 / 已有飞行|成本|整理版评价秒|我们的评价秒|适配秒|整理版 / 我们端到端秒|','|---|---|---:|---|---:|---:|---:|---:|---|']
rows=read('joint_independent');assert len(rows)==12
for x,y in zip(rows[::2],rows[1::2]):
 c=x['counts'];n=[c.get(k,0) for k in ['truck','drone','drone_existing']]
 assert x['trace']==y['trace'] and x['counts']==y['counts']
 lines.append(f"|{x['seed']}|{x['existing']}|{sum(n)}|{' / '.join(map(str,n))}|{x['best']:.2f}|{x['times']['peer']:.3f}|{y['times']['ours']:.3f}|{y['times']['adapter']:.3f}|{x['elapsed']:.2f} / {y['elapsed']:.2f}|")
lines+=['','## 模块归因','',
'历史不带函数剖析的 seed42 原生整机为106.957秒与1.836秒。函数剖析与分层计时是分开复跑，不能把其绝对秒数直接填进历史时间。','',
'|实现|模块（扣除嵌套的已测模块）|秒|','|---|---|---:|']
for m in ['peer','repro']:
 x=read('exclusive_time_'+m);elapsed=read('exclusive_'+m)['elapsed_seconds']
 for k,v in sorted(x.items(),key=lambda kv:-kv[1]):lines.append(f'|{m}|{k}|{v:.3f}|')
 lines.append(f'|{m}|整机记录|{elapsed:.3f}|')
lines+=['','共同域对照只能比较双方均能表示的动作。跨车、复用、多客户联合生成的增量影响用我们自己的原生消融评估。不同搜索轨迹的算子和候选计数会改变，不能将观测差额当作某一个特性的固定代价。没有使用 Gurobi，没有最优性证明。']
(P/'experiment_B.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
