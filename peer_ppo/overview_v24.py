"""Compact three-pass summary. Run after report_v24 and report_timing_v24."""
from statistics import mean
from report_v24 import ALL, LABEL, OUT, CASES, SEEDS, read, fleet


def main():
    lines=['50客户 4–10号 | 固定仓 | 每仓最多3辆 | 20轮 | 种子 7 / 14 / 42',
           '三遍均时含初解与20轮，前两遍分批、第三遍四版交错。每组质量只计一次。',
           '仓序为仓3+仓4；成本为可行解均值；降幅为逐种子相对初解的降幅平均。车数在各版本、种子和初末解之间均相同。',
           '算例 | 版本 | 车数 | 初始成本 | 末成本 | 运输费 | 等待费 | 三遍均秒 | 交错秒 | 初末可行 | 降本 | 均降幅%']
    for i in [0,*CASES]:
        for a in ALL:
            rows=[read(OUT/f'r{rep}_{c}_{s}_{a}.json') for c in CASES if i in (0,c)
                  for s in SEEDS for rep in (1,2,3)]
            q=rows[::3]
            for r in rows:
                assert r['initial_ok'] and r['final_ok'] and r['initial_hubs']==r['final_hubs']
                assert r['initial_hubs']==read(OUT/f"r1_{r['index']}_7_cap.json")['initial_hubs']
            n=len(q)
            nums=[mean(r['initial'] for r in q),mean(r['cost'] for r in q),
                  mean(r['final']['transport_cost'] for r in q),mean(r['final']['waiting_cost'] for r in q),
                  mean(r['seconds'] for r in rows),mean(r['seconds'] for r in rows[2::3])]
            lines.append(' | '.join([str(i or '全部'),LABEL[a],fleet(q[0]['final_hubs']) if i else '分列如下',
                          *[f'{v:.3f}' for v in nums],f'{n}/{n}',f"{sum(r['improved'] for r in q)}/{n}",
                          f"{mean(100*(1-r['cost']/r['initial']) for r in q):.3f}"]))
    (OUT/'overview.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8-sig')


if __name__=='__main__':
    main()
