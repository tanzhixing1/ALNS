"""Validate matched traces, replay schedules and print timings. No solving here."""
from statistics import mean, median
from unittest.mock import patch
from collections import Counter

import audit_mixed
from bench_v26 import OUT, CASES, ARMS, KEYS, design, path, verify, read, save


def collect(i, seed):
    rows = []
    for arm in ARMS:
        job = [i, seed, arm]
        r = read(path(job))
        verify(job, r)
        # Same V2.5 audit applies to both; it validates a V25-labelled
        # record, so feed it a temporary alias, never overwrite stored records.
        alias = dict(r, job=[i, seed, 'V25'])
        with patch.object(audit_mixed, 'read', lambda _:alias):
            checked = audit_mixed.validate(alias['job'])
        rows.append((r, checked))
    (b, base), (v, fast) = rows
    assert b['candidate_sha'] == v['candidate_sha']
    assert base['initial'] == fast['initial'] and base['final'] == fast['final']
    assert b['history'] == v['history'] and b['actions'] == v['actions']
    assert b['stats']['trials'] == v['acceleration'].get('bundles', 0)
    assert b['stats']['trials'] - v['stats']['trials'] == v['acceleration'].get('overloaded', 0)
    assert all(b['stats'][key] == v['stats'][key] for key in ('wins','feasible'))
    return dict(case=i, seed=seed, cost=fast['final']['cost'], initial=v['initial'],
                cpu25=b['cpu'], cpu26=v['cpu'], wall25=b['wall'], wall26=v['wall'],
                speed=b['cpu']/v['cpu'], swaps=fast['accepted'], feasible_rounds=fast['candidate_ok'],
                swap25=base['cpu_swap'], swap26=fast['cpu_swap'], counters=v['acceleration'])


def stats(data):
    d = {key:mean(r[key] for r in data) for key in (
        'cpu25','cpu26','wall25','wall26','cost','initial','swap25','swap26')}
    d.update(n=len(data), speed=d['cpu25']/d['cpu26'], wall_speed=d['wall25']/d['wall26'],
             saved_pct=100*(1-d['cpu26']/d['cpu25']), faster=sum(r['speed']>1 for r in data),
             median_speed=median(r['speed'] for r in data), min_speed=min(r['speed'] for r in data),
             max_speed=max(r['speed'] for r in data), adopted=sum(r['swaps'] for r in data),
             feasible_rounds=sum(r['feasible_rounds'] for r in data),
             counters=dict(sum((Counter(r['counters']) for r in data), Counter())))
    return d


def main():
    if not __debug__:
        raise RuntimeError('Enable assertions during audit')
    assert design() == read(OUT/'design.json')
    runs = [collect(*k) for k in KEYS]
    total = stats(runs)
    groups = {i:stats([r for r in runs if r['case']==i]) for i in CASES}
    lines = [
        'V2.5 / V2.6｜三仓、50 客户、10 箱，每例 17 纯送 + 17 纯取 + 16 双向。取货止于仓。',
        '7 例 × 3 种子 × 2 版 × 100 轮。9 进程，组内依次执行，轮换顺序。秒数含输入、初解、搜索及双方同样的路线快照，不含事后审计。',
        '全部配对的输入、初解、逐轮成本/动作/候选路线与分仓、采纳、终解、上游调度和换仓记录一致。每版 21/21 最终可行。',
        '两版均按原 V2.5 完整评价和独立重放复核；加速倍数为旧版平均 CPU 除以新版平均 CPU。',
        '', '场景 | 共同成本 | CPU25 | CPU26 | 加速倍数 | 墙钟25 | 墙钟26 | 采纳换仓次数']
    for i, r in [('全部',total), *groups.items()]:
        lines.append(f"{i} | {r['cost']:.4f} | {r['cpu25']:.3f} | {r['cpu26']:.3f} | {r['speed']:.2f} | {r['wall25']:.3f} | {r['wall26']:.3f} | {r['adopted']}")
    lines.extend(['','场景 | 种子 | 共同成本 | CPU25 | CPU26 | 加速倍数 | 墙钟25 | 墙钟26 | 采纳换仓 | V26评分次数 | 提前排除超载联合方案'])
    for r in runs:
        lines.append(f"{r['case']} | {r['seed']} | {r['cost']:.4f} | {r['cpu25']:.3f} | {r['cpu26']:.3f} | {r['speed']:.2f} | {r['wall25']:.3f} | {r['wall26']:.3f} | {r['swaps']} | {r['counters']['scores']} | {r['counters'].get('overloaded',0)}")
    save(OUT/'summary.json',dict(total=total, groups=groups, runs=runs))
    (OUT/'results.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8-sig')
    print(total)


if __name__ == '__main__':
    main()
