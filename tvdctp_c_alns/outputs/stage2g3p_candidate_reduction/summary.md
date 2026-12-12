# Stage 2G.3P Candidate Reduction Audit

本审计完成了一份固定 Heavy Regret audit dataset；首次采集已完成但报告后处理失败，因此执行了一次相同的恢复性重放。未运行 300-request main，未运行完整 pytest，未修改 production/tests/Regret。

## A. Candidate population

- raw attempts: 32,718
- van raw: 204
- drone raw: 32,514
- prefilter-surviving / exact-evaluated: 17,743
- canonical exact-feasible: 335
- customer-revision groups: 27
- unique customer IDs in Heavy fixture: 7
- drone share of exact candidates: 99.37%

候选分布的统计单位是一次 `revision × unassigned customer`：

| population | min | median | P75 | P90 | P95 | max |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| raw attempts | 12 | 1093.0 | 1806.5 | 1813.0 | 2065.0 | 2533 |
| prefilter surviving | 6 | 667.0 | 863.0 | 1059.6 | 1165.0 | 1453 |
| canonical feasible | 0 | 0.0 | 0.0 | 0.0 | 116.9 | 168 |
| van surviving | 0 | 4.0 | 8.0 | 8.0 | 8.7 | 11 |
| drone surviving | 0 | 667.0 | 854.5 | 1054.8 | 1159.4 | 1445 |

结论：17,743 次 exact evaluation 不是单个极端客户造成，而是 Heavy 各 revision 中的多数待插入客户都拥有数百至上千个候选。

Drone surviving candidate 组合：

- same-van: 6,718
- cross-van: 10,913
- multi-customer sortie: 11,911
- relaunch/existing-drone identity: 3,615
- unique launch/recovery van pairs: 9
- unique drone IDs: 6
- unique launch/recovery position pairs: 40

## B. Cheap-score quality

三种 score 都是 **HEURISTIC CHEAP SCORE**，均不调用 candidate fixed-point timing 或 canonical checker：

- Score A：van insertion distance delta / drone sortie distance。
- Score B：现有 local variable cost，加当前可直接判断的 van/drone activation fixed delta。
- Score C：Score B，加 optimistic local-arrival late indicator 和极小的 local-duration tie-break。

### Score A — Geometry / distance

| K | first recall | second recall | joint | selected customer | selected move | retained | reduction |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 5 | 51.85% | 37.04% | 37.04% | 16.67% | 0.00% | 135 | 99.24% |
| 10 | 51.85% | 51.85% | 51.85% | 16.67% | 0.00% | 266 | 98.50% |
| 20 | 51.85% | 51.85% | 51.85% | 16.67% | 0.00% | 526 | 97.04% |
| 50 | 62.96% | 59.26% | 59.26% | 50.00% | 50.00% | 1,306 | 92.64% |
| 100 | 74.07% | 59.26% | 59.26% | 50.00% | 33.33% | 2,606 | 85.31% |

### Score B — Local cost proxy

| K | first recall | second recall | joint | selected customer | selected move | retained | reduction |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 5 | 59.26% | 59.26% | 59.26% | 16.67% | 16.67% | 135 | 99.24% |
| 10 | 62.96% | 59.26% | 59.26% | 33.33% | 16.67% | 266 | 98.50% |
| 20 | 77.78% | 62.96% | 62.96% | 33.33% | 33.33% | 526 | 97.04% |
| 50 | 92.59% | 92.59% | 92.59% | 83.33% | 83.33% | 1,306 | 92.64% |
| 100 | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% | 2,606 | 85.31% |

### Score C — Cheap time-aware local cost

| K | first recall | second recall | joint | selected customer | selected move | retained | reduction |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 5 | 59.26% | 59.26% | 59.26% | 16.67% | 16.67% | 135 | 99.24% |
| 10 | 62.96% | 59.26% | 59.26% | 33.33% | 16.67% | 266 | 98.50% |
| 20 | 77.78% | 62.96% | 62.96% | 33.33% | 33.33% | 526 | 97.04% |
| 50 | 92.59% | 92.59% | 92.59% | 83.33% | 83.33% | 1,306 | 92.64% |
| 100 | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% | 2,606 | 85.31% |

分类 recall（van-first、drone/high-floor、same-van drone、存在 cross-van、存在 linked/relaunch）完整记录在 `candidate_recall.csv`；分类存在重叠，`sample_groups` 是各自分母。

Repair-level 指标是条件式离线模拟：每个真实 revision 独立 shortlist，再用已采集 exact objective 重算 Regret；如果较早 revision 已选错，没有伪造后续替代状态轨迹。

## C. Top-20 direct answer

Top-20 中表现最好的 score：`local_cost`。

- exact candidates: 17,743 → 526
- reduction: 17,217 (97.04%)
- first recall: 77.78%
- second recall: 62.96%
- joint top-2 recall: 62.96%
- selected customer match: 33.33%
- selected move match: 33.33%
- estimated timing/checker/signature/objective calls potentially avoided: 17,217 each
- recommendation is decided against the engineering thresholds (first ≥99%, second ≥98%, joint ≥98%, selected customer ≥95%).

- Top-20 recommendation: **NO**
Candidate-count reduction is not a runtime-speedup claim: raw generation, hard prefilter, shortlist sorting, repair control, and fixed overhead remain.

## D. Exact pruning

- existing hard prefilter rejected: 14,975
- candidates rejected later by canonical checker: 17,408
- canonical rejection-category hindsight counts (overlapping): service_assignment=17,408, time_window=1,834
- additional cheap hard rejects proven in this audit: 0
- main already-proven prefilter classes: downstream time-window, drone carrier, endurance/energy, sortie order, and direct time-window necessary conditions
- paper-mode safe additional pruning from this audit: NO — canonical failure labels alone do not prove a cheap pre-timing necessary condition
- 其中绝大多数 `service_assignment` failure 来自当前 revision 尚有其他未分配客户，是 Regret 部分构造状态的预期现象；它不是当前 candidate 特有的失败条件，不能据此剪枝。

## E. Progressive exact top-2

- admissible LB established: NO
- reason: geometry/local-cost proxies do not safely bound global exact objective delta under physical-drone reassignment, fixed-resource usage, synchronization, and canonical infeasibility penalties
- `EXACT PROGRESSIVE TOP-2 NOT YET PROVEN`

## F. Dominance

- proven safe rule: none
- removable candidates: 0
- status: `DOMINANCE NOT ESTABLISHED`
- shorter geometry alone does not prove no-worse timing, resource continuity, feasibility dependencies, or exact objective.

## G. Current recommendation

Rank:

1. Exact Incremental Timing for paper_mode.
2. Separately research an admissible objective-delta LB / exact necessary-condition pruning.
3. Use the best measured cheap-score Top-K only in an explicit fast/extended-mode experiment if its recall clears the thresholds.

For paper_mode:

- recommended exact optimization: retain full candidate population and reduce the cost of exact timing/propagation per candidate.

For extended/fast mode:

- recommended shortlist score: `local_cost`
- recommended K: Top-100（Local Cost 与 Time-aware Local Cost 均通过本轮四项工程阈值；优先选择更简单的 Local Cost）。

Reduction classes:

- Class A — strict paper-mode equivalent: 已有 hard necessary-condition prefilter；本审计没有证明新的 pruning、dominance 或 admissible-LB progressive rule。
- Class B — approximate/controlled: per-customer Local Cost Top-100，只建议进入 explicit fast/extended-mode 实验；Top-20 不合格。
- Class C — not recommended: global Top-K、geometry-only shortlist、随机删除、sampling/beam，以及没有 second-best 保护的极小 K。

## H. Direct answers

1. 17,743 次 exact evaluation 明显很多：median 667.0 candidates/customer-revision，不是单一离群点。
2. Top-20 对 true first 的 recall 是 77.78%。
3. Top-20 对 true second 的 recall 是 62.96%。
4. Top-20 selected-customer match 是 33.33%，因此是否明显改变 Regret 选择按该实测值和 95% 门槛判断。
5. Top-20 潜在少做 17,217 次 exact evaluation，但这只是调用量估计。
6. 现有 exact hard prefilter 已减少一部分；本审计未证明新的 paper-mode-safe 便宜规则。
7. 理论上可以用 admissible LB 做 progressive exact top-2；本审计尚未建立这样的 LB。
8. 对 paper_mode，下一步应先做 Incremental Timing；Top-K 只能作为 fast/extended mode 的近似实验。

## Git and validation

- production changed: NO
- tests changed: NO
- pytest run: NO（合同明确不要求完整 309 tests，且没有 production/test change）
- semantic oracle checks: PASS
- Heavy returned objective: `1128.0529725913307`
- Heavy returned fingerprint: `741fe198e7836553136b109eb7890eef13983044aa28608c7f8b9e90745b6f45`
- Heavy selected customers: `[16, 23, 22, 24, 7, 13]`
- Heavy trace digest: `41251d83d2b2e98fa15f030bca7388bc38fb2de4bf15cca5b1a997ebc74f0e2c`
- commit: NO

## Final

STAGE 2G.3P COMPLETE
NEXT TARGET = STAGE 2G.3A EXACT INCREMENTAL TIMING; optional fast-mode experiment local_cost Top-100
NO_COMMIT_REQUIRED
