# Stage 2G.4C Exact Candidate Pipeline Compression

本阶段是 audit + temporary runtime prototype。生产代码、tests、paper_mode 与完整微观 Ω(i) 均未修改。实测临时原型会在进程内替换 scorer，运行结束后立即恢复；A 的 lazy descriptor 路径尚未接入 production，因此 A 与 A+B+C 的 raw wall 明确标为 component model，不伪装成 integrated benchmark。

## A. Baseline

- raw: 32,718
- materialized: 32,718
- exact: 17,743
- raw floor: 9.954 s
- authoritative Heavy wall: 52.65 s
- 本次 Full Oracle capture wall: 77.301 s
- candidate objective wrapper inclusive (fixture + Oracle envelope): 42.730 s / 19,516 calls；权威 Regret exact 仍为 17,743

## B. Generation-side exact pruning / lazy enumeration

- logical candidates: 32,718
- actual full descriptor materializations: 17,835 (204 van + 17,631 hard-surviving drone)
- descriptor materialization reduction: 14,883 (45.49%)
- order rejects: 51
- endurance rejects: 2,056
- direct time-bound rejects: 824
- downstream time-bound rejects: 4,967
- carrier rejects: 6,985
- capacity/payload rejects: 0（本 Heavy fixture；规则仍必须保留）
- hard-prefilter operations: 32,514 drone + 204 van，逻辑检查数并未因轻量表示消失
- raw wall component model: 9.954 s → 7.836 s
- raw <5 s: NO
- candidate-structure memory audit: 70.19 MiB full captured dict graph → 5.49 MiB lightweight tuple graph
- paper-safe rules: YES；它们直接复用 canonical hard rejection predicate 的必要条件，不使用距离阈值/窗口/Top-K。
- production-ready: NO；本轮未把 lightweight group generator 接入 operators.py，raw wall 是已测组件的保守模型。

## C. Stronger admissible LB

- Stage 2G.4B old strict Grouping-B exact calls: 17,141
- contract-safe fixed-cost LB logical exact calls: 17,329
- reduction vs Full: 414 (2.33%)
- new LB components:
  - exact van/drone transport delta: EXACT LOCAL
  - newly activated van/drone fixed cost: PROVEN LOWER BOUND
  - waiting/synchronization: 0（waiting 不进入 total_cost）
  - route delay: 0（只影响 feasibility/timing，不直接进入目标）
  - candidate penalty: 0；未把其他 unassigned customer 当成当前 move 的不可消除 penalty
- fixed LB equals Full fixed delta: 15,956/17,743
- admissibility violations: 0
- local first/second mismatch: 0/0
- global first/second mismatch: 0/0
- Regret mismatch: 0
- paper-safe: YES as a bound；performance result is weak and does not justify production integration.

重要：4C 合同禁止把未来 repair 可消除的其他 unassigned penalty 加入 candidate-unavoidable LB。因此虽然 fixed-cost 项比 4B 更强，完整 4C-safe LB 反而可能比旧审计更保守；这是正确性优先的结果，不会用旧 penalty 假设制造虚假剪枝。

## D. Shared Grouping-B evaluation

| Metric | Baseline | B prototype | C symmetry prototype | B+C prototype |
| --- | ---: | ---: | ---: | ---: |
| Full exact suites | 17,743 | 17,329 | 15,429 | 15,065 |
| Physical derivations | 17,811 | 17,395 | 15,495 | 15,133 |
| Carrier derivations | 17,811 | 17,395 | 15,495 | 15,133 |
| Timing actual | 17,811 | 17,395 | 15,495 | 15,133 |
| Checker | 17,791 | 17,375 | 15,475 | 15,113 |
| Signature traversals | 71,142 | 69,480 | 61,880 | 60,430 |
| Measured wall | baseline authority 52.65s | 54.920s | 47.285s | 50.548s |

- average exact cost before: 2.406 ms / logical candidate（authoritative exact-stage amortization）
- C symmetry reuse after: 2.093 ms / logical candidate（同样成本模型，包含 cache amortization）
- reduction: 13.04%
- shared base Grouping-B contexts: 499 logical groups；临时原型共享 LB facts 与 strict-symmetry score cache。
- incremental route-prefix/suffix timing: NOT IMPLEMENTED；当前 canonical compute_timing 仍对每个真正 suite 完整运行。
- affected checker: NOT IMPLEMENTED；canonical checker 仍作为每个真正 suite 的唯一结果来源。
- objective delta reconstruction: 17,743/17,743 与 Full Oracle 一致，但 fixed usage 与 penalty 仍来自 canonical timing/checker，所以没有把算术重构冒充独立 delta checker。
- semantic mismatch (final Heavy business state): B=0, C=0, B+C=0
- paper-safe: NO for shared/delta production replacement；prefix timing 与 affected checker 尚未完成逐 candidate 证明。

## E. Drone symmetry reuse

- equivalence classes with >1 member: 2,314
- score reuse candidates: 2,314
- timing/checker suites avoided in C-only runtime: 2,314
- objective mismatch inside class: 0
- feasibility mismatch inside class: 0
- violation-set mismatch inside class: 0
- fixed-cost mismatch inside class: 0
- identity preserved: YES；cache 只复用 score，返回的 move 仍带原 drone ID 与完整 stable identity。
- paper-safe: PROVISIONAL for score reuse on this Heavy fixture；缺少全状态 focused tests 与逐 candidate timing-business-fact equality，故本轮不进 production。

## F. Combined result

Baseline:
- raw/materialized/exact: 32,718/32,718/17,743
- Heavy wall: 52.65 s

Combined:
- logical raw: 32,718
- actual materialized (lazy model): 17,835
- logical progressive exact requests: 17,329
- actual Full exact suites after symmetry: 15,065
- B+C measured Heavy wall: 50.548 s
- A+B+C component-adjusted wall: 48.430 s
- authoritative component estimate: 44.088 s
- speedup (component-adjusted measured): 1.09×
- raw floor: 7.836 s (component model)
- candidate-structure peak: 5.49 MiB (deep-size audit, not isolated process RSS)

因为 A 尚未接入，最诚实的实测组合数字是 B+C wall；A+B+C 只给 component-adjusted 与 authoritative-component 两种估算。两者都远高于 30 秒，不触发 20-customer sanity，更不运行 100/300 main。

## G. Semantic verification

- candidate identity: PASS（32,514 raw complete identities unique；Grouping-B partition missing/duplicate=0/0）
- feasibility: PASS for all symmetry classes and final B/C/B+C runs；affected-checker replacement NOT CERTIFIED
- timing: canonical timing used for every non-reused suite；strict-symmetry timing equality NOT CAPTURED per candidate，therefore production certification remains NO
- objective: PASS（Full reconstruction mismatch 0；runtime final objective exact）
- first: PASS（offline mismatch 0）
- second: PASS（offline mismatch 0）
- Regret: PASS（offline mismatch 0）
- selected customer: PASS `[16, 23, 22, 24, 7, 13]`
- selected move: PASS（business fingerprint exact）
- committed State: PASS `741fe198e7836553136b109eb7890eef13983044aa28608c7f8b9e90745b6f45`

## H. Bottleneck after optimization

1. Raw pipeline remains dominant at an estimated 7.836 s；logical 32,718 checks remain.
2. Strict contract-safe LB still requests 17,329 logical exact scores；fixed-cost LB cannot compensate for penalty LB=0.
3. Candidate-specific canonical timing/checker/signature remains the main cost；Grouping-B base facts alone do not make suffix propagation or global checker disappear.

## I. Direct answers

1. Raw 32,718 实际物化降到多少？**17,835 (prototype model)**；逻辑 Ω 仍为 32,718。
2. Raw pipeline 9.95s 降到多少？**约 7.836s (component model)**，没有低于 5s。
3. Strong LB 把 17,743 exact 降到多少？**17,329 logical requests**；叠加严格无人机对称后 Full suites 为 **15,065**。
4. Shared evaluation 让单候选便宜多少？已证明的 strict-symmetry amortization 从 2.406ms 降至 2.093ms，约 13.04%；真正 prefix/suffix/affected-checker 单 suite 降本尚未实现。
5. 三者叠加 Heavy 52.65s 降到多少？B+C 实测 **50.548s**；A+B+C component-adjusted **48.430s**，非 integrated A benchmark。
6. 是否进入30秒以内？**NO**。
7. 是否进入15秒以内？**NO**。
8. 是否进入10秒以内？**NO**。
9. 是否仍然100%保持Full True Regret-2？**最终 first/second/Regret/selection/committed State 是 100%**；但 shared timing/affected checker 尚未获得生产级逐 candidate 证明，因此没有修改 paper_mode。
10. 当前架构是否还有可能接近论文秒级？**仅靠本轮三项已证明部分不可能**；raw floor 与 15k+ canonical suites 仍是数量级障碍。
11. 下一步？**进入 Stage 2G.4D，重新审计论文 Ω(i) 的实现粒度**；若仍坚持当前微观 Ω，则必须先真正实现 incremental timing + affected checker，而不是继续微调 LB。

## Final

Ω(i) SEMANTICS = **PRESERVED**

GENERATION PRUNING = **PARTIAL**

STRONG LB = **PARTIAL**（admissible but not performance-effective）

SHARED EXACT EVALUATION = **PARTIAL**

COMBINED HEAVY = **50.548 s measured B+C; 48.430 s A-adjusted model**

PAPER-MODE BUSINESS SEMANTICS = **PASS for audit/runtime prototype; production unchanged**

NEXT TARGET = **Stage 2G.4D Paper Ω(i) Implementation Interpretation Audit**

NO PRODUCTION CHANGE
NO TEST CHANGE
NO 20/100/300 MAIN BENCHMARK
NO COMMIT

## Runtime semantic evidence

- B objective/fingerprint/selected/feasible: `1128.0529725913307` / `741fe198e7836553136b109eb7890eef13983044aa28608c7f8b9e90745b6f45` / `[16, 23, 22, 24, 7, 13]` / `True`
- C objective/fingerprint/selected/feasible: `1128.0529725913307` / `741fe198e7836553136b109eb7890eef13983044aa28608c7f8b9e90745b6f45` / `[16, 23, 22, 24, 7, 13]` / `True`
- B+C objective/fingerprint/selected/feasible: `1128.0529725913307` / `741fe198e7836553136b109eb7890eef13983044aa28608c7f8b9e90745b6f45` / `[16, 23, 22, 24, 7, 13]` / `True`
