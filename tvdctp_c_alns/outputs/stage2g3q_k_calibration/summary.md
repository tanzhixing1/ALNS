# Stage 2G.3Q Top-K Calibration

本轮仅采集真实 paper-mode Regret 前缀并做离线 shortlist 模拟；没有修改 production/tests/paper_mode，也没有运行完整 solver、300-request benchmark 或完整 pytest。

## A. Sample

- instance sizes: 10, 15, 20, 25 customers
- containers: 1 and 2
- seeds: 42, 7, 14
- fixtures: 9
- Regret decision revisions: 21
- customer-revision groups: 64
- total Full exact candidates: 8,953

| fixture | customers | containers | seed | decisions | groups | zero-candidate groups | exact candidates |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| n10_c1_s42 | 10 | 1 | 42 | 2 | 13 | 0 | 257 |
| n10_c1_s7 | 10 | 1 | 7 | 2 | 3 | 0 | 75 |
| n10_c2_s14 | 10 | 2 | 14 | 2 | 3 | 0 | 241 |
| n15_c1_s42 | 15 | 1 | 42 | 2 | 5 | 0 | 766 |
| n15_c1_s7 | 15 | 1 | 7 | 2 | 5 | 0 | 1,964 |
| n15_c2_s14 | 15 | 2 | 14 | 3 | 6 | 0 | 1,049 |
| n15_c2_s42 | 15 | 2 | 42 | 3 | 9 | 0 | 986 |
| n20_c2_s14 | 20 | 2 | 14 | 3 | 9 | 0 | 1,393 |
| n25_c2_s7 | 25 | 2 | 7 | 2 | 11 | 2 | 2,222 |

## B. Results

### K=50

- retained: 2,585
- reduction: 71.13%
- first recall: 93.75%
- second recall: 95.31%
- joint recall: 93.75%
- selected customer match: 95.24%
- selected move match: 95.24%
- Regret exact match: 93.75%

### K=75

- retained: 3,722
- reduction: 58.43%
- first recall: 95.31%
- second recall: 96.88%
- joint recall: 95.31%
- selected customer match: 95.24%
- selected move match: 95.24%
- Regret exact match: 95.31%

### K=100

- retained: 4,778
- reduction: 46.63%
- first recall: 100.00%
- second recall: 100.00%
- joint recall: 100.00%
- selected customer match: 100.00%
- selected move match: 100.00%
- Regret exact match: 100.00%

### K=150

- retained: 6,658
- reduction: 25.63%
- first recall: 100.00%
- second recall: 100.00%
- joint recall: 100.00%
- selected customer match: 100.00%
- selected move match: 100.00%
- Regret exact match: 100.00%

### Adaptive

- retained: 2,649
- reduction: 70.41%
- first recall: 93.75%
- second recall: 95.31%
- joint recall: 93.75%
- selected customer match: 95.24%
- selected move match: 95.24%
- Regret exact match: 93.75%

### Full

- retained: 8,953
- reduction: 0.00%
- first recall: 100.00%
- second recall: 100.00%
- joint recall: 100.00%
- selected customer match: 100.00%
- selected move match: 100.00%
- Regret exact match: 100.00%

分场景统计：

| method | scenario | n | first | second | joint | sample status |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| K=50 | ordinary_van_heavy | 16 | 87.50% | 93.75% | 87.50% | SUFFICIENT |
| K=50 | drone_required_high_floor | 19 | 100.00% | 100.00% | 100.00% | SUFFICIENT |
| K=50 | same_van_drone_top2 | 50 | 94.00% | 96.00% | 94.00% | SUFFICIENT |
| K=50 | cross_van_candidate_exists | 59 | 93.22% | 94.92% | 93.22% | SUFFICIENT |
| K=50 | multi_customer_candidate_exists | 16 | 87.50% | 87.50% | 87.50% | SUFFICIENT |
| K=50 | relaunch_linked_candidate_exists | 53 | 92.45% | 94.34% | 92.45% | SUFFICIENT |
| K=75 | ordinary_van_heavy | 16 | 87.50% | 93.75% | 87.50% | SUFFICIENT |
| K=75 | drone_required_high_floor | 19 | 100.00% | 100.00% | 100.00% | SUFFICIENT |
| K=75 | same_van_drone_top2 | 50 | 96.00% | 98.00% | 96.00% | SUFFICIENT |
| K=75 | cross_van_candidate_exists | 59 | 94.92% | 96.61% | 94.92% | SUFFICIENT |
| K=75 | multi_customer_candidate_exists | 16 | 93.75% | 93.75% | 93.75% | SUFFICIENT |
| K=75 | relaunch_linked_candidate_exists | 53 | 94.34% | 96.23% | 94.34% | SUFFICIENT |
| K=100 | ordinary_van_heavy | 16 | 100.00% | 100.00% | 100.00% | SUFFICIENT |
| K=100 | drone_required_high_floor | 19 | 100.00% | 100.00% | 100.00% | SUFFICIENT |
| K=100 | same_van_drone_top2 | 50 | 100.00% | 100.00% | 100.00% | SUFFICIENT |
| K=100 | cross_van_candidate_exists | 59 | 100.00% | 100.00% | 100.00% | SUFFICIENT |
| K=100 | multi_customer_candidate_exists | 16 | 100.00% | 100.00% | 100.00% | SUFFICIENT |
| K=100 | relaunch_linked_candidate_exists | 53 | 100.00% | 100.00% | 100.00% | SUFFICIENT |
| K=150 | ordinary_van_heavy | 16 | 100.00% | 100.00% | 100.00% | SUFFICIENT |
| K=150 | drone_required_high_floor | 19 | 100.00% | 100.00% | 100.00% | SUFFICIENT |
| K=150 | same_van_drone_top2 | 50 | 100.00% | 100.00% | 100.00% | SUFFICIENT |
| K=150 | cross_van_candidate_exists | 59 | 100.00% | 100.00% | 100.00% | SUFFICIENT |
| K=150 | multi_customer_candidate_exists | 16 | 100.00% | 100.00% | 100.00% | SUFFICIENT |
| K=150 | relaunch_linked_candidate_exists | 53 | 100.00% | 100.00% | 100.00% | SUFFICIENT |
| Adaptive | ordinary_van_heavy | 16 | 87.50% | 93.75% | 87.50% | SUFFICIENT |
| Adaptive | drone_required_high_floor | 19 | 100.00% | 100.00% | 100.00% | SUFFICIENT |
| Adaptive | same_van_drone_top2 | 50 | 94.00% | 96.00% | 94.00% | SUFFICIENT |
| Adaptive | cross_van_candidate_exists | 59 | 93.22% | 94.92% | 93.22% | SUFFICIENT |
| Adaptive | multi_customer_candidate_exists | 16 | 87.50% | 87.50% | 87.50% | SUFFICIENT |
| Adaptive | relaunch_linked_candidate_exists | 53 | 92.45% | 94.34% | 92.45% | SUFFICIENT |

## C. Failure analysis

- Top-75 failures: 5
- Top-100 failures: 0
- Top-150 failures: 0
- Top-75 failure structures: `{'van': 3, 'drone/cross-van/multi-customer': 1, 'drone/same-van/multi-customer': 1}`
- Top-100 failure structures: `{}`
- Top-150 failure structures: `{}`
- worst true-first Local Cost rank: 93
- worst true-second Local Cost rank: 94

代表性 Top-100 failure（最多 8 个）：

| fixture | rev | customer | candidates | kind | local rank | structure | local cost | exact delta | proxy gap |
| --- | ---: | ---: | ---: | --- | ---: | --- | ---: | ---: | ---: |

Local Cost 排低的直接原因是 proxy 只看局部距离和当前可见 fixed activation；exact delta 还受到全局 physical-drone identity、同步、资源使用和 infeasibility violation 数量变化影响。因此 failure rank 若系统性超过固定 K，需要结构保护或 adaptive K，不能只继续微调距离权重。

## D. Recommendation

- recommended K: 100
- why: 选择满足五项工程质量门槛的最小固定 K；K=100 是本样本中的最小达标值。
- candidate reduction: 46.63%
- expected semantic deviation: observed selected-customer mismatch 0.00%, selected-move mismatch 0.00%
- fixed K robust: YES

Adaptive K formula:

`min(150, max(50, ceil(0.15 * surviving_candidates)))`

- retained: 2,649
- reduction: 70.41%
- first/second/joint: 93.75% / 95.31% / 93.75%
- selected move match: 95.24%
- decision: does not pass; reject this formula without further tuning

## E. Fast-mode decision

Paper mode:

- Full Regret remains unchanged: YES

Fast/extended mode:

- recommended shortlist: Local Cost Top-K per customer
- recommended K: 100
- ready for implementation: YES

## F. Direct answers

1. K=50 不够。
2. K=75 不够。
3. K=100 够。
4. K=150 没有必要；更小 K 已达标。
5. 最小可靠 K：100。
6. 推荐 K 的候选减少量：4,175 (46.63%)。
7. 本轮 Top-75 的 5 个漏失为 3 个 van、1 个 cross-van multi-customer、1 个 same-van multi-customer；并非单一 drone 结构。样本不足类别标记为 `INSUFFICIENT SAMPLE`。
8. 下一步可以在 fast/extended mode 正式实现经校准的 Fast Regret；paper_mode 保持 Full。

## Git and validation

- production changed: NO
- tests changed: NO
- pytest run: NO（合同禁止完整 pytest，且没有 production/test change）
- collection note: 首次 25-customer 后处理遇到合法的 zero-candidate group，修复为单独计数并从 recall 分母排除后进行了恢复性重放。
- commit: NO

## Final

STAGE 2G.3Q COMPLETE
RECOMMENDED FAST-REGRET K = 100
NEXT = FAST-REGRET IMPLEMENTATION
NO_COMMIT_REQUIRED
