# Stage 2G.4A Candidate Explosion Root-Cause Audit

本阶段仅做只读审计；没有修改 production、tests、paper_mode、Top-K、Checker 或 Incremental Timing。

## A. Git

- HEAD: `82336906e2299dfce49190418e9ca03a3796a67d`
- production changed: NO
- tests changed: NO
- commit: NO

## B. Heavy candidate decomposition

- total raw: 32,718
- van raw: 204
- drone raw: 32,514
- exact evaluated: 17,743
- customer-revision groups: 27

当前真实代码的 drone raw 枚举公式是：

`Σ customer_tuple Σ launch_van Σ legal_launch_position eligible_drones(launch_van) Σ recovery_van Σ legal_recovery_position`。

其中 `customer_tuple` 不是全组合枚举，而是对每个 launch/recovery 锚点运行 `_extend_drone_customers` 后去重得到的贪心扩展 tuple。对每个 tuple，后续五重循环再完整展开。

### Drone breakdown（标签有重叠）

- same-van: 9,006 (27.70%)
- cross-van: 23,508 (72.30%)
- new sortie operation: 32,514 (100.00%)
- existing-sortie insertion: 0 (0.00%); production `_apply_move` 始终 append 新 sortie
- simple/fresh single-customer sortie: 5,310 (16.33%)
- all single-customer: 9,084 (27.94%)
- multi-customer: 23,430 (72.06%)
- relaunch/existing-drone identity: 13,509 (41.55%)
- historical carrier-transfer launch: 0 (0.00%)
- linked/carrier-transfer union: 23,508 (72.30%)

互斥交叉分类（same/cross × single/multi × fresh/relaunch）总和精确等于 32,514：

- cross_multi_fresh: 10,182 (31.32%)
- cross_multi_relaunch: 6,758 (20.78%)
- cross_single_fresh: 3,948 (12.14%)
- same_multi_fresh: 3,513 (10.80%)
- same_multi_relaunch: 2,977 (9.16%)
- cross_single_relaunch: 2,620 (8.06%)
- same_single_fresh: 1,362 (4.19%)
- same_single_relaunch: 1,154 (3.55%)

## C. Multiplication root cause

### 普通规模（P25附近）: revision 4, customer 13

- unassigned customers: 4
- customer tuples: 2 (multi-customer 1)
- eligible drones: 6
- eligible drones by launch van: `{"van_0": ["drone_0", "drone_1"], "van_1": ["drone_2", "drone_3"], "van_2": ["drone_4", "drone_5"]}`
- launch vans / route positions: 3 / 13
- recovery vans / route positions: 3 / 16
- launch/recovery van pairs: 9
- same-van / cross-van generated: 200 / 520
- single / multi-customer generated: 360 / 360
- relaunch-tagged: 300
- raw drone total: **720**
- prefilter-surviving drone: 409

### median附近: revision 2, customer 22

- unassigned customers: 6
- customer tuples: 3 (multi-customer 2)
- eligible drones: 6
- eligible drones by launch van: `{"van_0": ["drone_0", "drone_1"], "van_1": ["drone_2", "drone_3"], "van_2": ["drone_4", "drone_5"]}`
- launch vans / route positions: 3 / 13
- recovery vans / route positions: 3 / 16
- launch/recovery van pairs: 9
- same-van / cross-van generated: 300 / 780
- single / multi-customer generated: 360 / 720
- relaunch-tagged: 450
- raw drone total: **1080**
- prefilter-surviving drone: 667

### 最大customer-revision: revision 2, customer 21

- unassigned customers: 6
- customer tuples: 7 (multi-customer 6)
- eligible drones: 6
- eligible drones by launch van: `{"van_0": ["drone_0", "drone_1"], "van_1": ["drone_2", "drone_3"], "van_2": ["drone_4", "drone_5"]}`
- launch vans / route positions: 3 / 13
- recovery vans / route positions: 3 / 16
- launch/recovery van pairs: 9
- same-van / cross-van generated: 700 / 1820
- single / multi-customer generated: 360 / 2160
- relaunch-tagged: 1050
- raw drone total: **2520**
- prefilter-surviving drone: 1445

最大的乘法来源按潜在压缩规模排序：

1. launch×recovery 微观位置枚举：若仅按 `customer tuple × drone × launch van × recovery van` 保留一个内部代表，描述符为 1,674，当前额外展开 30,840 (94.85%)。这是潜力估计，不是已证明可删项。
2. multi-customer tuple：覆盖 23,430 (72.06%) 个 raw descriptor。
3. cross-van 笛卡尔积：覆盖 23,508 (72.30%) 个 raw descriptor。
4. homogeneous-drone identity 展开：在相同初始 carrier 与既有 sortie history 下归一化后为 29,766，可识别 2,748 个对称标签副本。
5. relaunch variants：覆盖 13,509 (41.55%)。

若只能优先减少一个维度，**最高影响的是 launch/recovery 微观位置笛卡尔积**；但它属于论文语义待决的结构压缩。当前最安全的先手是精确重复与真正同状态 homogeneous-drone 对称归并。

## D. Duplicate / symmetry audit

- raw drone descriptors: 32,514
- unique complete move identities: 32,514
- exact duplicate descriptors: 0
- symmetry-normalized business candidates: 29,766
- symmetric drone-label duplicates: 2,748
- drone-ID-agnostic structures: 16,257
- potential label structures merged when all drone IDs are ignored: 16,257
- position-index-collapsed physical candidates: 29,064
- potential position-index duplicates: 3,450

完整 identity 下的重复可以直接判断；symmetry-normalized 只归并初始 carrier 与既有 sortie history 完全相同的同质 drone。忽略全部 drone ID 或 position index 的数字仅是结构潜力上界，不能直接当作安全删除量。

## E. Paper evidence

| Dimension | Status | Evidence |
| --- | --- | --- |
| all feasible insertion strategies | EXPLICIT IN PAPER | PDF p.17, Eq. (94), Ω(i) is the set of all feasible insertion strategies; Regret uses smallest and second-smallest values. |
| van and drone alternatives | STRONGLY IMPLIED | p.17 Global repair evaluates positions on existing van routes and feasible drone sub-routes; the model permits either service mode. |
| every physical drone identity | NOT SPECIFIED | The mathematical model indexes drones, but the repair text never says every symmetric ID must be a distinct Regret candidate. |
| every launch × recovery micro-position | NOT SPECIFIED | p.17 does not define Ω(i)'s internal enumeration granularity. |
| cross-van strategies | STRONGLY IMPLIED | p.7–8 explicitly permits recovery by a different van; exhaustive Cartesian enumeration is not specified. |
| existing-sortie insertion positions | NOT SPECIFIED | Repair text mentions feasible drone sub-routes but no exhaustive insertion rule; current generator performs zero such insertions. |
| multi-customer sorties | STRONGLY IMPLIED | p.7 permits a drone to serve multiple customers per flight; neither full combination enumeration nor the current greedy tuple extension is specified. |
| every relaunch combination | NOT SPECIFIED | Repeated deployment is compatible with the model, but repair enumeration is undefined. |
| current exhaustive descriptor Cartesian product | CURRENT ENGINEERING EXTENSION | It follows the Python loop design, not an explicit paper algorithm. |

Conclusion: the paper **does not explicitly require** the current exhaustive descriptor-level Cartesian product. It requires the first and second best feasible insertion strategies, while leaving the representation and safe equivalence classes of Ω(i) unclear.

## F. “Insertion position” interpretation

- Interpretation A evidence: Ω(i) contains all feasible strategies, and the model explicitly represents drone/arc/vehicle decisions.
- Interpretation A limitation: the repair section never expands one strategy into every drone label and every launch/recovery index tuple.
- Interpretation B evidence: p.17 speaks in solution-level insertion strategies and optimal insertion, not internal generator descriptors.
- Interpretation B limitation: keeping only one result per coarse structure can delete the global second-best strategy required by Regret-2.
- Recommended interpretation: **Interpretation C — distinct solution-level strategies after quotienting proven exact symmetries; for any broader structural group retain at least the group's best two and require a new paper-mode contract.**
- confidence: MEDIUM. The paper is explicit about top-2 strategy semantics but ambiguous about Ω(i) construction granularity.

## G. Structural compression simulation

该模拟在已有 Full exact objective 上离线进行；组内 best-1/best-2 是 oracle 分析，不是可直接实现的 cheap pruning。

| Group | Keep | Full | Retained | Reduction | First | Second | Selected customer | Selected move |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 1 | 17,743 | 121 | 99.32% | 100.00% | 14.81% | 50.00% | 50.00% |
| A | 2 | 17,743 | 242 | 98.64% | 100.00% | 100.00% | 100.00% | 100.00% |
| B | 1 | 17,743 | 499 | 97.19% | 100.00% | 40.74% | 50.00% | 50.00% |
| B | 2 | 17,743 | 998 | 94.38% | 100.00% | 100.00% | 100.00% | 100.00% |
| C | 1 | 17,743 | 210 | 98.82% | 100.00% | 25.93% | 33.33% | 33.33% |
| C | 2 | 17,743 | 420 | 97.63% | 100.00% | 100.00% | 100.00% | 100.00% |
| D | 1 | 17,743 | 1,293 | 92.71% | 100.00% | 40.74% | 66.67% | 66.67% |
| D | 2 | 17,743 | 2,577 | 85.48% | 100.00% | 100.00% | 100.00% | 100.00% |

Grouping definitions:

- A: customer × service mode × van（drone 使用 launch van）
- B: customer × drone × launch van × recovery van
- C: customer × same/cross × single/multi × fresh/relaunch
- D: customer × customer tuple × launch van × recovery van × homogeneous-drone state-equivalence class

## H. Raw-generation floor

- raw-only replay wall: 12.646159 s
- replay returned hard-prefilter survivors: 17,631
- unwrapped loop/bookkeeping exclusive estimate: 1.136530 s

| Component | Calls | Inclusive s | Exclusive s |
| --- | ---: | ---: | ---: |
| cheap_energy | 84,430 | 0.632873 | 0.632873 |
| cheap_geometry | 132,923 | 0.498469 | 0.498469 |
| cheap_payload | 108,825 | 1.195541 | 1.195541 |
| descriptor_construction | 78,367 | 0.132183 | 0.132183 |
| descriptor_identity | 32,514 | 2.080010 | 2.080010 |
| downstream_route_check | 22,598 | 0.221404 | 0.221404 |
| eligible_drone_discovery | 279 | 0.002883 | 0.002883 |
| hard_prefilter | 32,514 | 7.853005 | 1.974623 |
| physical_and_carrier_check | 30,458 | 4.262867 | 4.262867 |
| tuple_extension_and_geometry | 5,240 | 1.418827 | 0.508776 |

计时包装会增加开销，因此 production-speed floor 采用 Stage 2G.2R 未插桩归一化数据：candidate generation exclusive ≈2.011 s，hard prefilter inclusive ≈7.943 s，合计约 **9.954 s**。即使 exact evaluation 完全免费，当前 32k raw pipeline 一次 Heavy Regret 仍约需 10 秒量级。

## I. Paper runtime plausibility

- Paper Table 4: 15 requests C-ALNS average 1.10 s.
- Paper Table 5: 25 requests C-ALNS average 4.21 s; 50 requests average 56.34 s.
- current repository: one 20-customer Heavy Regret alone has an approximately 9.954 s raw-generation/prefilter floor and 52.65 s Full total.
- verdict: **EXTREMELY UNLIKELY** that the current exhaustive drone descriptor architecture, executed unchanged, can reproduce the paper's seconds-level 15/25-request runtimes.
- primary reason: a single repair call expands 32,514 drone descriptors before exact scoring. CPU/language/hardware differences may contribute, but cannot be the sole engineering explanation.

## J. Recommended next step

1. Continue Top-K? Only as explicit fast/extended experiment; it does not answer paper-mode candidate semantics.
2. Change drone candidate generation? Not in this audit. First define a new paper-mode Ω(i) contract.
3. First dimension: safely remove exact duplicates and proven homogeneous-drone symmetry; highest-impact contract candidate is launch/recovery position compression with best-2 protection.
4. Paper-mode safe? Exact duplicates/symmetries can be Class A after proof tests. Broader structural compression is not yet safe.
5. New contract decision required? YES for structure-level Ω(i).
6. Incremental Timing should wait until after the candidate-generation contract decision; otherwise it optimizes tens of thousands of possibly over-expanded candidates.

### Proposal classes

- Class A: exact descriptor dedup and fully proven homogeneous-drone symmetry breaking.
- Class B — REQUIRES CONTRACT DECISION: per solution/service structure retain exact top-2, especially launch/recovery micro-position compression.
- Class C: Top-K, sampling, beam and other heuristic approximation.

## Final

CANDIDATE EXPLOSION ROOT CAUSE = greedy-generated customer tuples followed by exhaustive tuple × launch-position × drone-ID × recovery-position Cartesian expansion, dominated by micro-position, multi-customer and cross-van variants.

CURRENT EXHAUSTIVE DRONE ENUMERATION = ENGINEERING-OVEREXPANSION relative to explicit paper text; the exact replacement contract remains PAPER-AMBIGUOUS.

NEXT TARGET = define a paper-mode solution-level Ω(i) equivalence and best-2 structural candidate contract, beginning with proven drone symmetry and launch/recovery position grouping.

NO PRODUCTION CHANGE
NO TEST CHANGE
NO COMMIT

## Semantic integrity

- Heavy objective: `1128.0529725913307`
- Heavy fingerprint: `741fe198e7836553136b109eb7890eef13983044aa28608c7f8b9e90745b6f45`
- Heavy selected customers: `[16, 23, 22, 24, 7, 13]`
- Heavy feasible: `True`
- Heavy trace digest: `5762d4307cb6f77bb4b16eab177dddd4516796644fa1f6d861b4ef974cd28ea9`
