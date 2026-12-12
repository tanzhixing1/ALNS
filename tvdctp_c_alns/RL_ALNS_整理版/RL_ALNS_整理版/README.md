# RL-ALNS 整理版

原目录：`D:\【1】jx_work\RL_C_ALNS\数据结果_第二版`。新工程独立存放，原目录未修改。

这版提供可运行的 **LNS / ALNS / RL-ALNS**、Q-learning 训练与续训、固定模型求解、批量实验、结果导出和约束测试。核心只依赖 Python 3.10 及以上的标准库，不需要 GPU、PyTorch、Gurobi 或联网下载路网。

## 先运行

在 PowerShell 中：

```powershell
Set-Location -LiteralPath 'D:\【1】jx_work\RL_C_ALNS\RL_ALNS_整理版'
python main.py
```

默认运行一个单位明确的 6 客户演示实例，执行 100 次 RL-ALNS 迭代，结果写入 `outputs/`。也可以执行 `运行示例.ps1`。

```powershell
python main.py solve --algorithm alns --iterations 500
python main.py solve --algorithm lns --iterations 500
python main.py compare --iterations 100 --seeds 0 1 2
python main.py --help
```

结果 JSON 包含路线、到离时刻、成本分解、罚项、是否可行和每项违约；同名 CSV 记录每次迭代的算子、目标值、接受结果、奖励及探索率。`feasible=false` 表示本次搜索没有找到满足全部检查的解，不能把其含罚项目标值当作可行运输成本。

## 运行原始算例：先明确单位

原代码混用了欧氏坐标、路网公里距离、不同速度和未标注的最大里程。整理版不再按“某条距离大于 200”猜单位。

| 数据来源 | `auto` 默认行为 | 依据 / 注意事项 |
|---|---|---|
| 无路网矩阵的欧氏算例 | 保留旧 `距离/速度` 的数值口径，标记为 `legacy` | 原 JSON 没有完整物理单位说明，不能直接认定坐标是米或公里 |
| 深圳路网矩阵 | 地面矩阵按公里、速度按公里/分钟；无人机按经纬度球面直线距离 | 已核对原 `shenzhen_osm_matrix.py` 和 `真实数据/data_.py` 的生成逻辑 |
| 最大行驶距离 | 未标注时保留原数值 | 若 `10000` 表示米，请指定 `--range-unit m`；不自动把它当成 10 公里 |

若确认欧氏坐标单位为米、速度单位为公里/小时、最大里程单位为米，运行：

```powershell
python main.py solve --instance 'data/original/算例/5顾客/complex_vrp_data_5_1.json' --distance-unit m --speed-unit km/h --range-unit m --iterations 500
```

保留旧数值口径进行排查：

```powershell
python main.py solve --instance 'data/original/算例/5顾客/complex_vrp_data_5_1.json' --iterations 100
```

深圳实例：

```powershell
python main.py solve --instance 'data/original/真实数据/真实数据_深圳/Pdptw_SZ_5_001.json' --iterations 500
```

也可以在自己的 JSON 中永久写明单位，CLI 参数可以覆盖这些声明：

```json
"units": {"distance": "km", "speed": "km/min", "max_distance": "km"}
```

时间窗和服务时间沿用输入时间单位；声明速度为 `km/h` 时，程序转换为 `km/min`，相应时间窗应为分钟。坐标可通过 `coordinate_system` 声明 `cartesian` 或 `lonlat`。地面路网矩阵允许非对称，节点编号可以不连续。

## RL 已补齐的内容

原来的 `rl_log` 只有 ALNS 算子权重，没有状态、动作、Q 值和更新过程。新 RL 是 **表格型 Q-learning**：

- 状态：搜索阶段、停滞程度、当前解与最优解的差距、当前解是否可行，共 90 个离散状态。
- 动作：4 个破坏算子 × 4 个修复算子，共 16 个组合。
- 奖励：接受后目标变化、全局最优变化和接受反馈；每一步都更新，包括被拒绝的动作。
- 更新：`Q(s,a) ← Q(s,a) + α[r + γ max Q(s',·) − Q(s,a)]`；终止步不计算下一状态值。
- 探索：epsilon-greedy，探索率逐步下降；模型文件检查状态版本和算子顺序。
- 模式：在线学习、跨实例训练、续训、固定模型运行；固定模型运行不修改 Q 表或探索率。

训练演示实例：

```powershell
python main.py train --episodes 20 --iterations 500 --model models/q_policy.json
python main.py solve --model models/q_policy.json --iterations 500
python main.py train --resume --episodes 10 --model models/q_policy.json
```

`solve` 未传 `--model` 时默认在线学习并保存 `outputs/online_q_policy.json`；传入 `--model` 时默认固定模型运行，使用 `--learn` 才继续学习。可用 `--model-out` 指定保存位置。旧 `rl_log` 文件不能当作新 RL 模型加载。

在原 5 客户数据上训练，然后用其他实例测试：

```powershell
python main.py train --instances 'data/original/算例/5顾客/complex_vrp_data_5_1.json' 'data/original/算例/5顾客/complex_vrp_data_5_2.json' 'data/original/算例/5顾客/complex_vrp_data_5_3.json' --distance-unit m --speed-unit km/h --range-unit m --episodes 30 --iterations 500 --model models/my_policy.json
python main.py compare --instance 'data/original/算例/5顾客/complex_vrp_data_5_4.json' --distance-unit m --speed-unit km/h --range-unit m --model models/my_policy.json --iterations 500 --seeds 0 1 2 3 4
```

目录内附有 `models/demo_q_policy.json` 和 `models/synthetic_smoke_q_policy.json`，分别完成了 620 次（含续训）和 600 次 Q 更新，供检查训练和加载流程。它们是小规模验证模型，不是充分训练后的通用模型。正式实验应划分训练集与测试集，使用多个随机种子；这里的验证没有证明 RL 在所有算例上优于 ALNS。

## 批量实验与工具

```powershell
python main.py batch --instances 'data/original/算例/25顾客/*.json' --algorithm rl-alns --distance-unit m --speed-unit km/h --range-unit m --iterations 500 --limit 2
python main.py inspect --instances data/original --output outputs/inspection
python tools/generate_instance.py --customers 20 --seed 42 --output data/generated/20_seed42.json
python main.py solve --instance data/generated/20_seed42.json
```

`batch` 可接受文件、目录或通配符；导出汇总 CSV，单个坏实例会记录在失败 JSON 中；有失败时返回非零退出码。未提供模型的批量 RL 对每个实例从空 Q 表开始，避免无意的实例间训练泄漏。

TXT 转换器保留原格式信息，按显式单位生成新 JSON：

```powershell
python tools/convert_txt.py 'data/original_txt/算例/5顾客/complex_vrp_data_5_1.txt' data/converted/5_1.json --distance-unit m --speed-unit km/h --range-unit m
```

`--patience 0` 关闭停滞提前终止。`--time-limit` 是软时限：会在初始解构造完成或本轮算子完成后检查，不会中断正在进行的构造/修复操作。大规模、后悔插入和多种子批量实验会增加运行时间。

## 文件结构

```text
RL_ALNS_整理版/
  main.py                     统一命令行入口
  alns.py / lns.py             简单的算法导入入口
  rl_alns_solver.py            RL 导入入口
  rl_alns/
    problem.py                数据读取、单位、订单索引
    state.py                  路线状态、同步时序、约束和成本
    operators.py              初始解、4 个破坏和 4 个修复算子
    search.py                 三种算法的共享主循环
    rl.py                     Q-learning 与模型保存加载
    cli.py / io.py             运行、训练、对比、批量和输出
  data/demo.json              单位明确的演示实例
  data/original/              454 份按内容去重的原始实例
  data/original_txt/          原始 TXT 输入，供转换工具使用
  archive/original_code/      32 个原始 Python 文件，按原路径保留
  models/                    小规模验证用 RL 模型
  tools/                      实例生成、TXT 转换、来源整理
  tests/                      回归测试
  validation/                 本次验证结果与日志
  docs/                       来源清单、模型口径和代码审查说明
```

`archive/` 中的旧代码只作追溯，不参与新工程运行。原始作图、路网在线生成和历史参数替换脚本也保留在这里；没有把它们的硬编码批量改写行为接入新入口。历史图片、压缩包、旧权重和无关缓存仍在原目录，完整分类见 `docs/source_inventory.json`。

## 测试与模型边界

```powershell
python -m pytest -q
```

测试只需要额外安装 `requirements-dev.txt` 中的 pytest。核心运行没有第三方依赖。

本版修复并启用了重复/遗漏订单检查、逐订单时间窗、floor=1 无人机规则、无人机载荷/电池/距离、载体关联/数量、卡车携带无人机货物的载重、回收等待后续传播，以及集装箱送达后再发车的先后关系。每次评估重新计算，保证相同解重复评估得到相同目标。

这是基于原代码整理并补全的启发式模型，不是精确求解器。拖拉机按每箱一条固定路径构造，Hub 选择沿用最近中转点规则；不优化上游路径、跨车回收或同一无人机多次复用。总车辆数未设上限，沿用原代码用固定成本决定启用数量的口径。无人机能耗统一为 `(0.217 × 当前载荷 + 0.185) × 飞行距离` 的线性近似，系数可通过 JSON 配置；不再除以电池容量，也没有新增未经标定的悬停耗电假设。

旧结果可能曾受漏检或单位差异影响，不能与新目标值直接比较。深圳旧数据仍可能在当前搜索中违反电池或时间窗；结果会明确列出，不能据此断言数学上无可行解。详细说明见 `docs/代码审查与整理说明.md` 和 `validation/验证报告.md`。
