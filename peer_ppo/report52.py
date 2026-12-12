import json,statistics,sys
from pathlib import Path
p=Path(sys.argv[1]); rows=json.loads((p/'test.json').read_text()); summary=json.loads((p/'summary.json').read_text())
assert len(rows)==45 and all(r['rounds']==64 for r in rows)
lines=['# 第5.2节 PPO 留出实例实验','','训练实例 101–106，每个策略各384步。测试实例 701–703，搜索种子 7、14、42、77、98。每次64轮。冻结参数，PPO依概率采样，Q按原固定策略选择，ALNS保留运行内权重更新。每个实例20客户、1箱，来自整理版合成生成器。计时含初解和搜索，不含文件读取、训练和最终独立复核。','',
'|测试实例|种子|ALNS 成本 / 秒|Q 成本 / 秒|PPO 成本 / 秒|','|---:|---:|---:|---:|---:|']
for i in [701,702,703]:
 for seed in [7,14,42,77,98]:
  g={r['method']:r for r in rows if r['instance']==i and r['seed']==seed}
  lines.append(f'|{i}|{seed}|'+ '|'.join(f"{g[n]['cost']:.4f} / {g[n]['seconds']:.2f}"+('（不可行）' if not g[n]['feasible'] else '') for n in ['alns','q','ppo'])+'|')
lines+=['','|方法|可行次数 / 总次数|平均可行成本|平均秒数|','|---|---:|---:|---:|']
for k,s in summary.items():lines.append(f"|{k}|{s['feasible']}/{s['n']}|{s['mean_cost']:.4f}|{s['mean_seconds']:.2f}|")
for n in ['alns','q']:
 diffs=[r['cost']-next(o['cost'] for o in rows if o['method']==n and (o['seed'],o['instance'])==(r['seed'],r['instance'])) for r in rows if r['method']=='ppo']
 print(n,'ppo win/tie/loss',sum(x< -1e-8 for x in diffs),sum(abs(x)<=1e-8 for x in diffs),sum(x>1e-8 for x in diffs))
(p/'results.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
