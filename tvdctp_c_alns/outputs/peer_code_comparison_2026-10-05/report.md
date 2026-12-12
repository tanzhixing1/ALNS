# 师弟代码与当前复现：运行与结构比较

日期：2026-10-05。仓库 HEAD：`d36aab4`。本轮未修改任何生产算法、配置、测试和默认模式；新增内容仅在本审计输出目录。

## 结论

可以改进，而且这个包为候选爆炸提供了直接的实现线索：原始算法主要在既有地面路线位置和相邻弧上搜索；整理版进一步支持向既有无人机子路线插入单个客户。当前复现则对贪心构造的多客户 tuple、起飞位置、物理无人机 ID、回收车辆与回收位置做乘法展开。

不能把师弟版本的秒级运行直接解释成同模型加速：其搜索邻域、上游运输、无人机复用、目标函数、能耗与算子集合均与当前复现不同。原始代码还存在已复现的约束漏检。建议保留当前模型的严格约束评价能力，吸收路线局部插入与共享计算方式，并增加一个有明确合同的作者代码参考实验分支。

## 1. 先区分包内两套代码

- `archive/original_code/`：收到的原始代码，含根目录、`真实数据`、`真实数据 - 副本` 的分叉。原始主循环是 ALNS，所谓 `rl_log` 保存算子权重；根目录主循环未发现 Q-learning 或 PPO 更新。
- `rl_alns/`：2026-10-03 的整理重写，新增统一评估器、重复/楼层等检查、标准库 CLI 与真正的表格 Q-learning。README/审查说明明确承认模型边界及原有缺陷。

本轮运行了整理版，也直接运行了 archive 根目录的原始 ALNS；对另两份原始分叉做了静态核对，其中 Regret 也为 truck-only，真实数据版本明确注释楼层检查保持未补齐。不能把整理版新增的功能追认成论文原始实现。包内文件来源说明也不能独立证明这些历史文件就是发表实验所用的最终版本。

## 2. 本次新运行结果

执行环境：Windows，bundled Python 3.12，复用既有 PythonProject venv 的 numpy/pytest 库。旧 venv 的 Python 启动器失效，未安装依赖或改写该环境。全部搜索关闭停滞提前终止，运行规定轮数。

### 2.1 对齐基础输入的 20 轮探索测试

从当前复现 `generate_toy_data(seed=42)` 导出坐标、客户、送取货重量、楼层、时间窗、容器分组、车辆速度和固定/距离成本。送/取货在整理版中拆成两类订单；20 客户因此对应 40 条订单记录。能耗系数按固定速度代数转换后运行。

| 客户/容器 | 实现 | 搜索 seed | 轮数 | 算法 elapsed 秒 | 最终目标 | 自身检查器可行 |
|---|---|---:|---:|---:|---:|---|
| 10 / 1 | 当前复现 Full paper | 42 | 20 | 1.950 | 808.423889 | 是 |
| 10 / 1 | 整理版 ALNS | 42 | 20 | 0.225 | 829.463544 | 是 |
| 20 / 2 | 当前复现 Full paper | 42 | 20 | 106.957 | 1123.110179 | 是 |
| 20 / 2 | 整理版 ALNS，无计时包装控制 | 42 | 20 | 1.836 | 1352.825862 | 是 |
| 20 / 2 | 整理版 ALNS，调用量计时包装 | 42 | 20 | 2.013 | 1352.825862 | 是 |
| 20 / 2 | 原始根目录 ALNS | 42 | 20 | 0.759 | 1194.690168（旧记录） | 旧检查器声称是，独立检查不合格 |

这些是单次探索运行，其中部分短测试与其他进程并行；elapsed 包含初始解和搜索，不包含进程启动/退出和导出。没有重复测量置信区间，因此不是正式性能验收。

**这里只对齐输入，不构成同数学模型对照。** 整理版每箱一台独立 tractor 固定路径，当前复现 20/2 测试使用一台 tractor 连续运两箱；整理版同车回收、单无人机单 sortie、车辆可动态新增；复现支持同/跨车回收、物理无人机连续复用和限定车队。目标值也未用同一外部评价器重算，所以不能用上表计算解质量 gap 或宣称 58 倍同模型加速。

### 2.2 整理版自带 generated 20 客户实例：100 轮

这是另一个实例：1 容器、20 客户、27 条送取货订单。不是复现的 20 客户 toy。

| seed | ALNS 秒 | ALNS 目标 | 在线 Q-learning 秒 | 在线 Q-learning 目标 | 可行 |
|---:|---:|---:|---:|---:|---|
| 42 | 7.921 | 41.685593 | 8.025 | 41.614380 | 两者均是 |
| 7 | 9.366 | 41.335397 | 7.810 | 40.612206 | 两者均是 |
| 14 | 9.804 | 41.685593 | 13.801 | 41.685593 | 两者均是 |

每次 RL 从空 Q 表在线学习；没有进行充分训练、冻结模型泛化测试。两种子目标略优，一种子相同，不能据此宣称普遍优于 ALNS。seed 14 的 RL 选择 Regret 59 次、ALNS 31 次，RL 反而更慢：学习到的选择并不自动降低计算成本。

### 2.3 原始 25 客户实例：单位敏感性

文件：`data/original/算例/25顾客/complex_vrp_data_25_1.json`。整理版 RL-ALNS、seed 0、20 轮：

| 输入解释 | 秒 | 目标 | 罚项 | 可行 |
|---|---:|---:|---:|---|
| auto / legacy（旧数值口径） | 1.833 | 21294.657995 | 20000 | 否，电池违规 |
| 显式坐标米、速度 km/h、里程米 | 1.113 | 185.945305 | 0 | 是 |

显式米解释是一个建模假设，不是本轮证明的原数据单位。它说明单位足以改变可行性和结果量级，必须与论文/Gurobi输入定义对齐后才能作最终比较。

## 3. 原始代码约束缺陷：实际复现

使用同一个单订单小实例，宽时间窗、足够载荷，只有一个 floor=1 客户：

| 人工构造的违规 | 原始 `check_feasibility_full` | 整理版 `evaluate` |
|---|---|---|
| floor=1 客户由 truck 服务 | feasible=True，罚项0，floor 列表空 | feasible=False，floor 违规 |
| 两台 truck 重复服务该订单 | feasible=True，罚项0，duplicate 列表空 | feasible=False，重复订单违规 |

根因：原始 `pdptw_state.py` 创建 `served_by` 后没有填充；楼层检查遍历空列表，重复服务检查未有效落地。

原始 20/2 实跑旧检查器也返回 True，但最终解有 6 个无人机专属客户在 truck 上，以及两条无人机路线缺少其声明的起飞端点：`path=[11,8], launch=10`；`path=[24,21,3], launch=19`。按完整 `launch + customers + recovery` 表示审计，11/24 不在合法服务位置；旧检查器仅看客户是否在任意 path 出现，不能认证这样的解。

原始能耗口径也不统一：构造/候选处使用 `0.5*w + 0.18*distance` 上界；旧 route metrics 使用 `(0.217*payload+0.185)*(distance/battery)` 累计后再与 battery 比较。不能直接移植为论文物理能耗。

可复跑证据：`invariant_checks.json`、`original_bridge20_checked.json`。

## 4. 结构异同及其意义

| 维度 | 原始 archive | 整理版 | 当前复现 |
|---|---|---|---|
| 主框架 | ALNS、SA、轮盘赌、分段权重 | LNS/ALNS/表格 Q-learning 共用 loop | C-ALNS、SA、权重，尚无 RL |
| Regret 候选 | 仅 truck 的全部插入位置 | truck + 同车相邻弧新飞行 + existing drone 插入 + 新车辆 | van + 贪心多客户 tuple 后大量无人机微观组合 |
| Regret second | 全部已生成位置中次小值 | 全部已生成候选中次小值 | 完整当前微观候选中的次小值；严格稳定排序 |
| 4 个 repair | greedy / drone-first / local / regret | 同左 | global / local / regret / bundle cascade |
| 新 drone sortie | 一般同车相邻弧 | 同车相邻弧，单客户启动 | 同/跨车、多位置、多客户新 sortie |
| existing sortie 插入 | 根目录普通 Regret 未做 | 显式 `drone_existing`，可逐次形成多客户飞行 | 当前 `_apply_move` append 新 sortie，无对应 move 类型 |
| 多客户形成 | 初解把 truck 连续块下放 | 往已有 drone route 插入单个客户 | 普通 Regret 先 greedy 扩展其他 unassigned 客户 |
| 物理无人机 | 新路线新 ID | 一物理无人机一 sortie，不复用 | 跨 sortie 身份、载体流与复用 |
| 上游 | 每箱一固定路径、nearest Hub | 同左，补就绪检查 | 多容器 tractor/trailer 事件与就绪传播 |
| 等待成本 | 进入 objective | 进入 objective | 仅报告，不进入 total_cost |
| 新候选试算 | 原地插入/回滚，部分副作用不足 | 原地插入/回滚、评价重算派生事实 | 候选选择性复制 + 共享上下文 + 全局 timing/checker |
| 车辆数 | 动态新增，不设全局数量上限 | 同左 | 按既定 fleet/仓库资源使用 |
| 时间窗 | 漏检/同步后重算风险 | 检查逐订单迟到；可搜索罚项状态 | 严格 canonical 检查，最终可行；部分构造允许未分配罚项 |
| 完整搜索状态的接受 | 按罚项目标进行 SA，没有独立可行性门控 | 可以接受不可行状态，另存 best feasible，最终优先返回可行解 | 完整 repair 后不可行候选一律拒绝，SA 只作用于可行候选 |
| 相关性删除 | 根目录主要按距离 | 距离、重量差字典序 | 复现按其固定论文合同实现；不可因同名直接视为等价 |

同为 16 动作不表示同一算法。动作名称、顺序和 repair 内容均不同，整理版 Q 文件不能直接用于复现 registry。

允许不可行中间搜索状态是一种搜索策略，和最终把违反硬约束的解判为可行是两件事。统一比较需要同时对齐最终可行性和中间状态接受合同；本轮没有改变复现的硬拒绝行为。

## 5. 秒级运行从哪里来

当前复现本次 20 轮：

- Regret 5 次，累计约 92.846 秒，约占总 elapsed 86.8%。
- Regret 原始候选 69,673；硬预筛存活并精确评价 37,941。
- 整体 timing 实际执行 40,148；签名 156,670 次。
- Full 最佳解用 2 台物理 drone 执行 7 个 sorties，说明复用确实改变模型与成本。

整理版同输入/能耗对齐 20 轮的计数测试：

- Regret 6 次。
- **全部 repair 加初解**候选评价仅 9,429 次；evaluate 总计9,650（含最终复核）。
- 单次客户插入 options 最大40、均值20.68。
- `_candidate_cost` 按类型：truck2206、new_truck246、new_carrier456、相邻弧新 drone3377、existing drone3144。
- existing drone 占候选试算约33.3%，是实际用到的邻域，不只是未调用的接口。
- evaluate 包装累计1.830秒，约占带包装整段2.013秒的90.9%；即使整理版，主要成本仍是评价，只是候选更少、模型与评价结构更简单。

上述计数范围不同，不能直接据此算候选减少率。证据支持：主要差异是**邻域表示 + 单次评价复杂度**，不是 Q-learning 或单纯 Python/硬件。

## 6. 改进顺序

### P0：确定“作者实现参考”与“论文能力增强”两条实验合同

把 archive 的实际邻域作为作者代码参考，而把现有严格模型保留为增强能力基线。用统一实例、费用、能耗、时间单位和硬约束检查器做实验；明确记录同/跨车、复用、资源数、等待成本、上游运输、普通插入是否同时插其他客户。不能静默把现有 paper_mode 改成 truck-only。

这为未完成的 2G.4E 增加了直接作者实现证据，但不自动解决发表版本溯源。M1/结构内 Best-2 是精确计算组织；只取相邻弧、只取单客户/同车、删除其他 drone ID 是邻域限制，二者必须区分。

### P1：补 existing sortie 单客户插入，分清普通 repair 和 bundle repair

在复现新增显式 move 类型 `insert_into_existing_sortie(sortie_id, position, customer)`。固定既有 launch/recovery 与载体结构，评价插入位置；将已有多客户飞行维护起来。普通修复围绕当前 customer 插入，专门的 cascade/bundle 修复负责联合重建。

该方向同时减少反复 greedy tuple 重建并补足当前缺失邻域，最值得优先试验；它会改变候选集合，不能声称与旧 Full 完全等价。先放明确实验模式，通过约束/解质量验收后再决定默认合同。

### P2：共享 group base facts 与精确受影响评价

按 revision/van/sortie 缓存路线前缀时间、载荷、suffix 可行边界、carrier history、tuple geometry。候选运输距离直接用边差计算；必要时精确传播受影响后缀，并扩展到相关 sortie、回收车辆、物理 drone 和同步闭包。保留 full evaluator 回退和逐候选对照。

组内返回稳定排序下的精确 Best-2，不能先评17k个再截断，也不能把组内 Best-1当 Regret-2。4B/4C 已显示现有 LB 剪枝不足，应优先减少每个必须评价候选的工作。

### P3：先低成本候选，再昂贵 fallback

同车、相邻弧、existing sortie 可做显式快速实验邻域；跨车、多客户新 sortie 做独立增强实验。若目标是保持旧 Full精确语义，不能在找到一个可行插入后就跳过其他候选；只有可证明下界/支配条件才允许省略其评价。

### P4：再接 RL

可复用整理版的 state/action/reward、冻结模型、续训、checkpoint 格式设计，但重新定义动作映射与奖励。当前目标是缩短 runtime，可加入按算子耗时归一化的改进奖励，单独验证；不能直接加载其16动作 Q表。Q-learning适合作为低依赖实验基线，不等于 PPO/RL论文方法的复现。

### 你的 Gurobi 最有价值的用法

统一 5/10 客户实例，固定启发式返回的服务模式、弧、载体/物理身份后，用同一MILP模型检查是否存在合法时间/资源安排，并按论文目标重算费用。对比节点服务、载重、楼层、时窗、容器就绪、跨车、复用、固定成本。先做模型一致性，再比较最优值gap，最后比较同时间预算下的解质量与速度。

本轮未运行 Gurobi，也未把两套状态自动转换成同一 MILP 解；因此整理版的 feasible 只代表其自身检查器通过。

## 7. 验收建议

1. 模型合同差异表确定后，建立统一JSON适配器和外部解验证器。
2. 第一轮只实现 existing-sortie 单客户插入实验邻域，运行10/20客户、多个seed、同迭代和同时间预算两套对照。
3. 精确增量评价必须对完整候选的目标、时序、约束集合、first/second、稳定tie、最终State与RNG做 differential 验证；改邻域的版本用质量/可行性测试，不能要求旧轨迹相等。
4. 再测 Heavy 和100/300轮。先报告 raw/精确评价量/每候选成本，避免把表示压缩误当成已实现速度收益。

不在本报告承诺秒级目标或固定加速倍数。本次对比已经证明路线局部邻域值得实现与检验，尚未证明可在保留全部现有能力时取得整理版的耗时。

## 8. 本轮验证和复跑

- 整理版 `python -m pytest tests -q -p no:cacheprovider`：**45 passed in 1.55s**。
- 当前复现未改生产代码，未重跑完整pytest；新跑10/20客户各20轮均通过自身可行性检查。
- 原始代码缺陷复现：floor与duplicate漏检均复现，不是断言失败后已修复；本轮没有修复原始代码。
- 整理版重复评价检查均相同，零罚项结果与违约结果均保存。
- 未运行长训练、200客户收敛、完整同模型100/300轮、Gurobi交叉验证。
- 没有创建Git提交；原有PDF已删除状态和其他未跟踪文件保持现状。

审计脚本 `audit_probe.py` 在独立进程导入对应实现，仅在进程内包装调用统计，退出后无生产改动。所有新JSON保存在本目录。

```powershell
$env:PYTHONPATH = 'D:\STUDY\STUDY\PythonProject\.venv\Lib\site-packages'
$pythonExe = 'C:\Users\19088\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
$probe = 'tvdctp_c_alns/outputs/peer_code_comparison_2026-10-05/audit_probe.py'
& $pythonExe $probe prepare
& $pythonExe $probe invariants
& $pythonExe $probe peer --instance 'tvdctp_c_alns/outputs/peer_code_comparison_2026-10-05/bridge_n20_seed42_energyaligned.json' --iterations 20 --seed 42 --name peer_bridge20_energyaligned_control --no-profile
& $pythonExe $probe repro --customers 20 --iterations 20 --seed 42 --name repro20_full_s42
```
