# Stage 2G.4B Exact Structural Top-2 Audit

本报告保留完整微观 `Ω(i)`；分组只改变求整个集合真实 first/second 的计算方式，不删除论文候选。

## A. Core conclusion

- Ω(i) changed: **NO**
- Full micro candidate semantics preserved: **YES**
- structural partition exact: **YES**
- Heavy raw / drone raw / exact: 32,718 / 32,514 / 17,743
- Grouping A/B missing candidates: 0
- Grouping A/B duplicate group assignment: 0
- stable production tie-break preserved: YES
- production/test/paper_mode changed: NO
- commit: NO

严格下界 Progressive Top-2 在 Grouping A 与 B 上均达到 100% 局部和全局一致，但 exact evaluation 仅小幅减少，未达到 80% 成功门槛。因此本次 Heavy 审计判定：**STRUCTURAL EXACT TOP-2 = PARTIAL**。

## B. Group statistics

| Grouping | Groups | Full | candidates/group mean | median | P90 | max | theoretical local Top-2 outputs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B | 499 | 17,743 | 35.56 | 28.00 | 78.00 | 155 | 998 |
| A | 121 | 17,743 | 146.64 | 137.00 | 339.00 | 540 | 242 |

- Grouping B: `customer × drone × launch-van × recovery-van`
- Grouping A: `customer × service-mode × launch-van`

两者都在每个 customer-revision 内构成 partition；每个当前 micro candidate 恰好进入一个结构组。

## C. Group-local cost structure

### Exact-local components

- truck/tractor/trailer delta：0，插入动作不修改这些路线。
- van candidate 的局部前驱—客户—后继 route-distance delta。
- drone candidate 新增 sortie 的完整 drone-distance transport cost。
- fixed usage delta 在 full objective breakdown 中可精确重构；但当前 used_drones 优先来自 timing physical routes，因此在不跑 full timing 的严格 LB 中保守取 0。
- waiting cost 不进入当前 optimized `total_cost`；它只以 `waiting_cost_reported_not_optimized=True` 报告。
- `transport_delta + exact_fixed_delta + candidate_penalty - base_penalty` 对 17,743/17,743 exact deltas 精确重构。
- enumeration-time `move.cost` 与 exact-local component 不一致：1,787/17,743；因此本报告没有把 Local Cost proxy 当作 Exact-local。

### Admissible lower bound

`LB = exact_transport_delta + minimum_unavoidable_candidate_penalty - base_penalty`。

若动作后仍有 unassigned customer，canonical checker 必然至少产生一个 unassigned violation，因此 minimum penalty 是一个 `infeasible_penalty`；否则取 0。其他潜在 violation penalty 均非负，所以该 LB 严格满足 `LB <= exact objective delta`。

- admissibility violations: 0
- LB already equal to exact delta: 36/17,743 (0.20%)
- canonical candidate feasible flag true: 335/17,743
- candidate penalty histogram: `{40000.0: 4203, 50000.0: 439, 60000.0: 52, 30000.0: 7315, 20000.0: 4115, 10000.0: 1284, 0.0: 335}`

### Stronger production-local proxy audit

- Heavy empirical bound violations: 0
- exact-local minus production-local gap min/max: 0.000000 / 169.000000
- mismatching candidates: 1,787/17,743

该 proxy 在本次 Heavy 数据上没有越过 exact objective，但 `used_drones` 的 canonical fixed-cost 计数依赖 full timing physical routes；在建立跨所有状态的代码级证明前，它只能标记为 **HEAVY-VALIDATED / NOT YET PROVEN PAPER-SAFE**。

### Heuristic-only components

- 仅按客户距离、最近 launch/recovery、Local Cost 排名但不处理 penalty 的做法，不是严格下界。
- optimistic timing、slack proxy、几何邻近和历史 Top-K 命中率只能作为 HEURISTIC，不能用于 exact early-stop。

## D. Progressive local Top-2

停止条件采用完整 stable key：

`min (LB, mode-order, identity) of remaining >= current local second (exact, mode-order, identity)`。

因此 equal-objective tie 仍按 production 的 van-before-drone 和完整 identity 顺序处理。

| Grouping | Full exact | Progressive exact | Reduction | Eval/group mean | median | P90 | P95 | max | Local first | Local second | Global first | Global second | Regret | Selected customer | Selected move |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B | 17,743 | 17,141 | 3.39% | 34.35 | 25.00 | 78.00 | 96.00 | 155 | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% |
| A | 17,743 | 16,443 | 7.33% | 135.89 | 85.00 | 339.00 | 393.00 | 540 | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% |

这是用 Full Oracle 验证 Progressive 结果，而不是用 Oracle 决定评价顺序；评价顺序和停止条件只依赖候选 LB、已经获得的 exact scores 与 stable identity。

作为非证明性对照，把 production-local proxy 暂当下界时：

| Grouping | Progressive exact | Reduction | All Top-2/selection matches | Safety status |
| --- | ---: | ---: | ---: | --- |
| B | 15,493 | 12.68% | 100.00%/100.00%/100.00% | Heavy-validated, not generally proven |
| A | 15,070 | 15.07% | 100.00%/100.00%/100.00% | Heavy-validated, not generally proven |

## E. Launch × recovery audit

每个表中 descriptor cell 还保留 customer tuple 维度；`unique position cells` 则折叠 tuple multiplicity。

| Scale | rev/customer | drone | van pair | tuples | naive cells | cheap order impossible | raw | unique position cells | endurance | energy | time bound | other hard | hard feasible | pairwise dominance proven | progressive exact | LB-pruned |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| small | 2/7 | drone_0 | van_0→van_1 | 5 | 180 | 0 | 180 | 36 | 19 | 0 | 20 | 139 | 2 | 0 | 2 | 0 |
| median | 2/23 | drone_2 | van_1→van_0 | 5 | 175 | 0 | 175 | 35 | 1 | 0 | 72 | 69 | 33 | 0 | 33 | 0 |
| largest | 2/21 | drone_1 | van_0→van_0 | 7 | 294 | 105 | 189 | 27 | 15 | 0 | 19 | 0 | 155 | 0 | 155 | 0 |

结论：二维笛卡尔积仍需生成足够信息以证明 hard feasibility 和 LB，但不需要每个 hard-feasible cell 都构造完整 candidate State、执行 full timing/checker。没有证据时本报告不声称 pairwise dominance；实际精确剪枝来自 admissible-LB branch-and-bound。

## F. Shared-computation audit

### Reusable route/timing/carrier data

- 同一 Grouping B 共享 customer、drone ID、launch/recovery van、base state 和 route arrays。
- 每个 van route position 的 base arrival/departure、prefix timing 和 suffix latest-feasible boundary 可按 revision/van/position预计算。
- `_drone_physical_local_check` 当前对每个 descriptor 重新遍历既有 sorties、重建 per-drone carrier chain、current carrier、availability time 和 capacity events。
- `_drone_downstream_route_feasible` 当前从 recovery position 向 route suffix 重放；同一 recovery cell 可共享。
- sortie customer tuple 的 distance/energy/payload base segment 可按 tuple 与端点缓存。
- exact candidate 当前重复执行 State selective copy、完整 signature、physical/carrier route derivation、timing 和 canonical checker；Progressive 方法可直接避免未评价候选的整套工作。

### Captured current full profile

- evaluation contexts built: 17,743
- compute timing actual executions: 17,810
- canonical checker calls: 17,790
- physical-route derivations: 17,810
- carrier-sortie derivations: 17,810
- state signature calls: 71,139

Grouping B 可避免 602 套 candidate exact context/timing/checker/signature；Grouping A 可避免 1,300 套。raw hard-prefilter 的共享计算尚未在本 prototype 中实现，因此不计入已实现收益。

## G. Drone symmetry

严格状态等价条件：

- 相同 initial carrier 与 home warehouse；
- 相同有序 existing sortie history（launch/recovery vans、nodes、positions、customers、times）；
- 因上述历史与相同 base routes 推导出的 current carrier、current location、availability time 完全相同；
- 相同 payload/resource capability；当前模型没有 per-drone 异质 capacity/battery 参数或持久 payload；
- 相同 relaunch state、warehouse-return status、future carrier linkage。

- raw symmetric descriptors: 2,748
- hard-feasible/exact symmetric score reuse: 2,314
- paper-safe use法：保留所有 drone-ID micro identities 与 stable tie-break，只对严格等价 class 复用 exact score；不能把两个逻辑候选从 Ω(i) 中删除为一个。

## H. Performance estimate

| Method | Raw descriptors needed | Full exact evaluations needed | Timing/checker/signature candidate calls avoided | ESTIMATED wall | ESTIMATED speedup |
| --- | ---: | ---: | ---: | ---: | ---: |
| Current Full | 32,718 | 17,743 | 0 | 52.65 s | 1.00× |
| Grouping B Progressive | 32,718 | 17,141 | 602 | 51.20 s | 1.03× |
| Grouping A Progressive | 32,718 | 16,443 | 1,300 | 49.52 s | 1.06× |

估算公式把当前约 42.696 秒的 exact-stage 按 candidate evaluation 数量线性缩放，并保留 9.954 秒 raw-generation/hard-prefilter floor。这是 `ESTIMATED`，不是实装 benchmark。

## I. Paper-runtime plausibility

- structural Top-2 alone: **PARTIAL / NOT PERFORMANCE-VIABLE YET**。当前严格 LB 只让 exact-stage 调用减少 3.39%（B）或 7.33%（A），不能形成数量级加速。
- structural Top-2 + group-aware raw reuse：有机会低于当前估算，需要把 route prefix/suffix、carrier chain 和 tuple geometry 共享推进到 hard-prefilter。
- structural Top-2 + Incremental Timing/Affected Checker：可显著降低仍需评价的候选单次成本，但若 raw pipeline 保持不变，约 9.95 秒 floor 仍阻止可信的个位数结论。
- structural Top-2 + group-aware raw reuse + incremental timing/affected checker：**PLAUSIBLE TO APPROACH ~10 SECONDS; SINGLE-DIGIT UNPROVEN**。
- verdict: Top-2 分解数学上精确，但当前可证明界的实用剪枝不足；必须转向 exact reuse/delta evaluation 与 raw-stage sharing。

## J. Direct answers

1. Does Ω(i) still contain all micro insertion strategies? **YES.**
2. Are we deleting paper candidates? **NO.** 只分解计算并聚合 local Top-2。
3. Why is group best-2 sufficient? 任一组内第三名或更差者前面已有两个同组候选，因此不可能成为全局 first/second。
4. Can local best-2 be found without exact-scoring every candidate? **YES, but only marginally on this Heavy audit**；严格 LB progressive stop 数学正确性为 100%，但仍需评价绝大多数候选。
5. Which grouping is safest? **Grouping B**，保留 drone identity 及 launch/recovery van，仅在微观 position/tuple 内部求解。
6. Which grouping has highest performance potential? **Grouping A**。
7. Can exact evaluations fall from 17,743 to <2,000? **NO with the currently proven strict LB**；Grouping B 仍为 17,141。
8. Can they fall below 1,000? **NO**；严格 LB 下 A/B 分别为 16,443/17,141。
9. Is ~53s to single-digit likely from structural Top-2 alone? **NO**，raw floor 本身约 9.95 秒；当前线性估算仍在 10 秒以上。
10. What next? 先做 Grouping B 的 exact shared-computation / delta-evaluation prototype：复用 route position timing、carrier chain、tuple geometry 与 checker unaffected scope；同时研究能否对 fixed usage 和 timing/feasibility 建立更强的可证明界，再以 Full mode 做 identity/objective/regret differential tests。

## Final

Ω(i) SEMANTICS = **PRESERVED**

RECOMMENDED GROUPING = **customer × drone × launch-van × recovery-van (Grouping B)**

STRUCTURAL EXACT TOP-2 = **PARTIAL**

NEXT TARGET = **Grouping B exact shared timing/carrier/checker delta evaluation, plus a stronger proven feasibility/fixed-cost bound and differential verification.**

NO PRODUCTION CHANGE
NO TEST CHANGE
NO COMMIT

## Semantic integrity

- Heavy objective: `1128.0529725913307`
- Heavy fingerprint: `741fe198e7836553136b109eb7890eef13983044aa28608c7f8b9e90745b6f45`
- Heavy selected customers: `[16, 23, 22, 24, 7, 13]`
- Heavy feasible: `True`
- Heavy trace digest: `353b8f60c42281b8f7d84b1ff9708f969bcf66d447732c82266408725f5b5246`
