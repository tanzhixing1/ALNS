# Stage 2G.4D Paper Repair Candidate Granularity Audit

本轮只做论文证据审计与 Full Oracle 离线合同模拟。没有修改 production、tests、paper_mode、Top-K、Incremental Timing 或 Checker。

## A. Paper evidence

### Paper explicitly defines

- PDF p.17：Global greedy 对 existing van routes 上所有可行 insertion positions 和 feasible drone sub-routes 做评价。
- PDF p.17：Ω(i) 是 customer i 的全部 feasible insertion strategies；Regret 使用这些 strategy objective 的最小值和次小值。
- PDF p.7–8：问题解空间允许单次飞行连续服务多个客户、不同 van 回收、仓库/客户节点 launch/recovery。
- PDF p.11–12：模型显式具有 physical drone flow、van-drone rendezvous synchronization、hard time window。

### Paper strongly implies

- insertion strategy 至少必须区分 van route、drone sub-route、launch/recovery route structure，并覆盖同/跨 van。
- route/sub-route 内必须寻找可行插入位置；但这不等于每个位置必须作为 Regret 顶层对象物化。

### Paper leaves unspecified

- physical drone ID 是否必须是 Regret 顶层维度；
- launch index × recovery index 是否必须全部成为顶层 alternatives；
- 插入单个 i 时是否先 greedy 扩展出多客户 tuple；
- existing sortie insertion 与 new sortie construction 的具体比例；
- Ω(i) 的内部搜索算法、缓存、局部 Top-2 与 tie-break 实现。

| Candidate dimension | Paper evidence | Status | Current implementation |
| --- | --- | --- | --- |
| van route identity | p.16 Stage 2 van routes; p.17 existing van routes | EXPLICIT | van_id is top-level |
| van insertion position | p.17 all feasible insertion positions on existing van routes | EXPLICIT | every route index is a micro candidate |
| drone service mode | p.7 each customer served by van or drone; high-floor by drone | EXPLICIT | van/drone alternatives |
| physical drone ID | model variables indexed by d ∈ D; Repair text does not say ID-level enumeration | AMBIGUOUS | every eligible named ID expanded |
| launch van | p.7 vans launch drones; p.17 associated launch routes must be adjusted | STRONGLY IMPLIED | all launch vans enumerated |
| launch position | p.7 launch at warehouse/customer; p.17 insertion positions/sub-routes | STRONGLY IMPLIED | every launch route index expanded |
| recovery van | p.7–8 different-van docking explicit | EXPLICIT | all recovery vans enumerated |
| recovery position | p.7 rendezvous nodes; no Repair enumeration granularity | STRONGLY IMPLIED | every recovery route index expanded |
| cross-van recovery | p.7–8 explicit capability/example; p.17 flexible launch/recovery | EXPLICIT | 23,508 raw cross-van descriptors |
| multi-customer sortie | p.7 continuous flight may serve multiple customers | EXPLICIT | 23,430 raw multi-customer descriptors |
| customer tuple variants | Repair inserts customer i; no tuple-generation algorithm is given | NOT SPECIFIED | greedy _extend_drone_customers tuples |
| relaunch physical drone identity | model has continuous drone flow/battery reset; Repair enumeration absent | AMBIGUOUS | 13,509 raw relaunch-tagged descriptors |
| carrier transfer state | p.7–8 flexible docking and carried drone flow | STRONGLY IMPLIED | derived per descriptor |
| every micro Cartesian-product combination | no formula/algorithm lists tuple×positions×ID×recovery product | NOT SPECIFIED | current five/six-level nested expansion |

### Reference algorithm, kept separate

Ropke–Pisinger 的原始 regret-2 把每个 request 在每条 route 内的 minimum-cost position 作为该 route 的 insertion cost，再比较 best route 与 second-best route；并利用每次只改变一条 route 避免重算其他 routes。原始公开技术报告：[Ropke & Pisinger](https://di.ku.dk/forskning/Publikationer/tekniske_rapporter/tekniske-rapporter-2004/04-13.pdf)。

但是本论文在 5.1.3 没有用该引用限定 Ω(i)；Ropke–Pisinger 只在 5.1.4 的 adaptive weight mechanism 被引用。本论文自己的公式写的是 feasible insertion strategies 的 first/second，故经典 second-best route 只能作为实现线索，不能覆盖本论文原文。

## B. Current implementation

Current Regret drone candidate =

`seed customer → greedy tuple extension over launch/recovery nodes → launch route/index → candidate physical drone ID → recovery route/index → new sortie descriptor → hard prefilter → exact State`

- `_extend_drone_customers` 从 seed i 出发，反复加入令 sortie distance 最小且 basic-feasible 的其他 unassigned customer。
- `_enumerate_feasible_drone_moves_for_customers` 对 tuple × launch position × named drone × recovery route × recovery position 做显式笛卡尔展开。
- `_apply_move` 对 drone move 始终 `append(move.sortie)`；没有 existing-sortie insertion operator。
- raw 32,514 个 drone descriptor 全部是 unique full identity；代码没有 higher-level paper strategy object。

Does current implementation exactly follow an explicit paper enumeration rule? **NO.** 它覆盖论文能力，但具体笛卡尔积是当前工程选择。

## C. Problem capability vs Repair enumeration

| Structure | Problem capability | Exhaustive top-level Repair enumeration required? |
| --- | --- | --- |
| cross-van | EXPLICIT, p.7–8 and p.17 | NOT SPECIFIED；必须覆盖，但可作为 sub-route 内部变量 |
| multi-customer | EXPLICIT, p.7 | NOT SPECIFIED；未规定插入 i 时重建 tuple |
| relaunch/continuous drone flow | Model-supported / strongly implied | NOT SPECIFIED at Repair level |
| launch/recovery positions | Feasible rendezvous locations required | all feasible positions must be considered；top-level materialization NOT SPECIFIED |
| physical drone ID | Model index d is explicit | top-level Regret identity AMBIGUOUS，尤其同质资源 |

## D. Customer tuple audit

- Does paper require Regret insertion to greedily extend customer tuple? **NO explicit evidence.**
- p.17 把 Regret 描述为 reinserting customer i；group insertion 被单独放在 Multi-node cascade repair 的 bundle B 中。
- 当前 `_extend_drone_customers` 却在普通 Regret 对 i 的每次枚举中重新贪心构造多客户 tuple，然后再全展开。
- Verdict: **CURRENT ENGINEERING CHOICE / POTENTIAL OPERATOR-BOUNDARY MISMATCH**。多客户飞行是论文能力，但普通 Regret 中 greedy bundle rebuilding 并非论文明确要求。

## E. Existing sortie audit

- Paper: p.17 使用 feasible drone sub-routes 和“inserting customer i”的语言；p.15/17/18 把 disrupted sub-route repair 与 coordinated reconstruction 作为结构对象。
- Current: new-sortie operations = 32,514 raw；existing-sortie insertion = 0。
- Verdict: **PAPER-AMBIGUOUS, POTENTIAL SEMANTIC MISMATCH**。重新构造 multi-customer new sortie 能表达一部分连续服务，但不能据此证明覆盖所有“把 i 插入既有 drone sub-route”的位置；这既可能过度生成 new sorties，也可能遗漏论文邻域。

## F. Candidate contracts

### M0 — Current Micro-Exhaustive

- definition: Current concrete micro Ω
- raw structural shells: 32,718
- feasible structural groups: 17,743
- output representatives: 17,743
- representatives/customer median/P90/max: 667/1059.6/1453
- paper support: Plausible conservative reading; Cartesian materialization not specified
- first recall: 100.00%
- second recall: 100.00%
- joint top-2 / Regret exact: 100.00%/100.00%
- selected customer/move: 100.00%/100.00%
- runtime plausibility: EXTREMELY UNLIKELY
- actual offline cost: all 17,743 micro exact evaluations；N/A: every micro candidate is a top-level candidate

### M1 — Route/Carrier Structural Best-2

- definition: Hierarchical computation of the same micro top-2
- raw structural shells: 1,438
- feasible structural groups: 1,293
- output representatives: 2,577
- representatives/customer median/P90/max: 88/146.2/200
- paper support: Reasonably compatible with route/sub-route wording
- first recall: 100.00%
- second recall: 100.00%
- joint top-2 / Regret exact: 100.00%/100.00%
- selected customer/move: 100.00%/100.00%
- runtime plausibility: PLAUSIBLE only with a real group-local optimizer
- actual offline cost: all 17,743 micro exact evaluations；NO current optimizer; Full Oracle is used offline

### M2 — Service-Structure Best-2

- definition: Mathematically exact partition top-2 if internals are exhaustive
- raw structural shells: 239
- feasible structural groups: 237
- output representatives: 474
- representatives/customer median/P90/max: 18/22.0/22
- paper support: Paper does not define this service taxonomy
- first recall: 100.00%
- second recall: 100.00%
- joint top-2 / Regret exact: 100.00%/100.00%
- selected customer/move: 100.00%/100.00%
- runtime plausibility: PLAUSIBLE only with a real group-local optimizer
- actual offline cost: all 17,743 micro exact evaluations；NO current optimizer; Full Oracle is used offline

### M3 — Route-level Best-1

- definition: Changes second-strategy semantics when top two share a route
- raw structural shells: 121
- feasible structural groups: 121
- output representatives: 121
- representatives/customer median/P90/max: 5/6.0/6
- paper support: Classical ALNS-like, but paper True Second is broader
- first recall: 100.00%
- second recall: 14.81%
- joint top-2 / Regret exact: 14.81%/14.81%
- selected customer/move: 50.00%/50.00%
- runtime plausibility: PLAUSIBLE
- actual offline cost: all 17,743 micro exact evaluations；NO current route-local optimizer; Full Oracle is used offline

### M3B2 — Route/Sub-route Best-2

- definition: Hierarchical computation of the same micro top-2
- raw structural shells: 121
- feasible structural groups: 121
- output representatives: 242
- representatives/customer median/P90/max: 10/12.0/12
- paper support: Strongly compatible with insertion-position and sub-route wording
- first recall: 100.00%
- second recall: 100.00%
- joint top-2 / Regret exact: 100.00%/100.00%
- selected customer/move: 100.00%/100.00%
- runtime plausibility: MOST PLAUSIBLE if exact route-local top-2 is implementable
- actual offline cost: all 17,743 micro exact evaluations；NO current optimizer; Full Oracle is used offline

## G. Contract comparison table

| Contract | Paper support | Ω semantics | Heavy output reps | First | Second | Selected move | Runtime plausibility | Risk |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| M0 | Plausible conservative reading; Cartesian materialization not specified | Current concrete micro Ω | 17,743 | 100.00% | 100.00% | 100.00% | EXTREMELY UNLIKELY | Performance / overexpansion |
| M1 | Reasonably compatible with route/sub-route wording | Hierarchical computation of the same micro top-2 | 2,577 | 100.00% | 100.00% | 100.00% | PLAUSIBLE only with a real group-local optimizer | Medium implementation/proof risk |
| M2 | Paper does not define this service taxonomy | Mathematically exact partition top-2 if internals are exhaustive | 474 | 100.00% | 100.00% | 100.00% | PLAUSIBLE only with a real group-local optimizer | High contract-design risk |
| M3 | Classical ALNS-like, but paper True Second is broader | Changes second-strategy semantics when top two share a route | 121 | 100.00% | 14.81% | 50.00% | PLAUSIBLE | Unacceptable True Regret-2 risk |
| M3B2 | Strongly compatible with insertion-position and sub-route wording | Hierarchical computation of the same micro top-2 | 242 | 100.00% | 100.00% | 100.00% | MOST PLAUSIBLE if exact route-local top-2 is implementable | Medium proof risk |

### Candidate type accounting on 17,743 hard-feasible micro rows

- Type 1 — distinct M1 route/carrier structures: 1,293
- Type 2 — strict homogeneous physical-label-only extras: 2,314 exact（raw evidence 2,748）
- Type 3 — proven same final business State despite descriptor/index difference: 0；没有证据就不把 3,450 position-index-collapsed raw pairs算成 same State
- Type 4 — distinct micro timing/position alternatives inside one M1 route/service structure: 14,136
- accounting total: 17,743

Type 4 说明“同一结构内部有大量不同业务 State”；因此只能精确求结构内 best-2，不能任意保留一个位置。Type 2 可以考虑score reuse，但 logical identity/tie-break 是否保留要在 4E 写清。

## H. Runtime compatibility

- M0: **EXTREMELY UNLIKELY**。当前单次 Heavy Regret 的 raw floor 已约 9.95s，15/25 request 秒级不相容。
- M1: **PLAUSIBLE DIRECTION**。顶层输出 2,577；只有出现真正route/carrier-local exact top-2 optimizer 才有性能价值。
- M2: **PLAUSIBLE BUT CONTRACT-ARBITRARY**。顶层输出 474，但论文没有 same/cross×single/multi×fresh/relaunch 这套分类。
- M3: **RUNTIME-PLAUSIBLE, SEMANTICALLY UNSUITABLE**。输出 121，但 True Second recall 明显下降，不能作为当前 True Regret-2 合同。
- M3B2: **MOST RUNTIME-PLAUSIBLE EXACT HIERARCHY**。输出 242，与 M0 top-2 数学等价；仍需 route/sub-route 内部 exact top-2 算法，不能先评价 17,743 再截断。

论文 1.10/4.21/56.34s 不能唯一反推出实现，但更符合 route/sub-route-local insertion 与增量更新，而不符合当前每个微观descriptor 构造 Full State + global timing/checker 的做法。

## I. Recommended interpretation

PAPER DOES NOT UNIQUELY SPECIFY Ω(i) IMPLEMENTATION GRANULARITY.

- PRIMARY = **M1 Route/Carrier Structural Best-2**。它是最保守的层次化候选合同：保留 tuple、carrier equivalence、launch/recovery vans；位置作为结构内部精确变量，返回 local best-2。
- SECONDARY = **M3B2 Route/Sub-route Best-2**。更接近经典 ALNS route-local insertion，候选规模更接近论文 runtime；但必须在 4E 明确定义 drone sub-route identity 和 exact internal second。
- REJECT = **M3 Best-1 for True Regret-2**；它只保 first，真实 second 与选择结果不稳定。
- M0 保留为 Full Oracle / 最保守参考，但拒绝继续作为默认性能实现目标；M2 仅作探索性上界，不建议直接定约。
- Confidence: **MEDIUM**。论文清楚规定能力和 first/second，但没有公开 candidate data structure 或局部插入代码。

## J. Direct answers

1. Ω(i) 数学上允许当前微观组合吗？**只要它们形成不同可行插入后解，就可以属于 Ω(i)；但当前 greedy tuple 组合不一定穷尽论文 Ω，也不因被生成就自动是论文要求的顶层表示。**
2. 论文明确要求全部当前微观组合物化吗？**NO。**
3. physical drone ID 必然是顶层维度吗？**NO；模型索引明确，Repair 粒度 ambiguous。**
4. 每个 launch×recovery index pair 必须是顶层 alternative 吗？**NO；必须被正确考虑，但可以内部优化。**
5. Regret 必须 greedy 重建 multi-customer tuple 吗？**NO evidence；这是 current engineering choice。**
6. 为什么只有 new sorties？因为枚举器只调用 `_make_drone_sortie`，`_apply_move` 只 append；代码没有修改existing sortie 的 move 类型。
7. 与论文一致吗？**PAPER-AMBIGUOUS / POTENTIAL SEMANTIC MISMATCH。**
8. definitely paper-required：van/drone service choice、feasible van positions、drone sub-routes、same/cross-van、multi-customer capability、constraints。
9. engineering choices：greedy tuple extension、named-ID 全展开、launch/recovery 双 index 顶层化、new-sortie-only、Full State per descriptor evaluation。
10. 最佳平衡：**PRIMARY M1；若 4E 能精确定义 sub-route identity，则 M3B2 是更高性能 secondary。**
11. 能降到 hundreds/thousands 吗？**YES as output scale：M1=2,577，M3B2=242；但当前 actual exact work 仍是 17,743。**
12. 保持 True Regret-2 吗？**M1/M2/M3B2 在结构内精确返回best-2 时 YES；M3 best-1 NO。**
13. 论文唯一指定答案吗？**NO。它只部分规定粒度。**

## Final

PAPER Ω(i) IMPLEMENTATION GRANULARITY = **PARTIALLY SPECIFIED / AMBIGUOUS AT DATA-STRUCTURE LEVEL**

CURRENT MICRO-EXHAUSTIVE GENERATOR = **PLAUSIBLE BUT OVEREXPANDED, AND NOT EXPLICITLY PAPER-REQUIRED**

RECOMMENDED CANDIDATE CONTRACT = **M1 Route/Carrier Structural Best-2; M3B2 as secondary route/sub-route interpretation**

ESTIMATED HEAVY CANDIDATE SCALE = **M1 2,577 or M3B2 242 output representatives; actual low-cost evaluation not yet implemented**

NEXT TARGET = **STAGE 2G.4E CANDIDATE CONTRACT**

NO PRODUCTION CHANGE
NO TEST CHANGE
NO PAPER_MODE CHANGE
NO MAIN BENCHMARK
NO COMMIT
