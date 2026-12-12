"""Interleaved timing control. Keep the primary two-pass results intact."""
from statistics import mean, median
from report_v24 import load, KEYS, ALL, LABEL, fmt, read, validate, OUT, save
from timing_v24 import schedule


def main():
    base=load()
    runs={}
    for i,s,a in schedule():
        r=read(OUT/f'r3_{i}_{s}_{a}.json')
        ref=base[i,s,a]
        assert r['repetition']==3 and validate(r.copy())==r
        assert all(ref[k]==v for k,v in r.items() if k not in {'seconds','cpu_including_load','repetition'})
        runs[i,s,a]=r
    assert set(runs)==set(base)
    text=['第三遍：同一算例、种子连续跑四个版本，版本顺序轮换。84 次均复现先前路线、成本和每轮轨迹。',
          '保留前两遍，第三遍单列；三遍合并均值仅作描述。单位秒，CPU 包括读入，实际耗时含初解与 20 轮。',
          '版本 | 第三遍实际均值 | 第三遍实际中位 | 第三遍CPU均值 | 三遍实际均值 | 三遍CPU均值 | 三遍取中位再平均']
    summary={}
    for a in ALL:
        rows=[runs[*k,a] for k in KEYS]
        walls=[base[*k,a]['wall']+[runs[*k,a]['seconds']] for k in KEYS]
        cpus=[base[*k,a]['cpu']+[runs[*k,a]['cpu_including_load']] for k in KEYS]
        summary[a]=dict(wall=mean(x['seconds'] for x in rows),median=median(x['seconds'] for x in rows),
                        cpu=mean(x['cpu_including_load'] for x in rows),all_wall=mean(map(mean,walls)),
                        all_cpu=mean(map(mean,cpus)),robust=mean(map(median,walls)))
        text.append(LABEL[a]+' | '+' | '.join(map(fmt,summary[a].values())))

    text+=['','前者 vs 后者 | 第三遍较快组数 | 第三遍配对时间比中位数 | 三遍中位数较快组数']
    for j,a in enumerate(ALL):
        for b in ALL[:j]:
            ratios=[runs[*k,a]['seconds']/runs[*k,b]['seconds'] for k in KEYS]
            def mid(k,arm):
                return median(base[*k,arm]['wall']+[runs[*k,arm]['seconds']])
            text.append(f'{LABEL[a]} vs {LABEL[b]} | {sum(x<1 for x in ratios)}/21 | {median(ratios):.3f} | {sum(mid(k,a)<mid(k,b) for k in KEYS)}/21')
    text+=['','算例 | 种子 | 第三遍版本 | 实际秒 | CPU秒 | 三遍实际中位数 | 三遍实际均值']
    for (i,s,a),r in runs.items():
        w=base[i,s,a]['wall']+[r['seconds']]
        text.append(f"{i} | {s} | {LABEL[a]} | {r['seconds']:.3f} | {r['cpu_including_load']:.3f} | {median(w):.3f} | {mean(w):.3f}")
    (OUT/'timing.txt').write_text('\n'.join(text)+'\n',encoding='utf-8-sig')
    save(OUT/'timing_summary.json',summary)
    print(summary)


if __name__=='__main__':
    main()
