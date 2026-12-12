"""Build a factual local validation report from saved outputs and source hashes."""

import hashlib
import json
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    validation = root / "validation"
    inventory = json.loads((root / "docs" / "source_inventory.json").read_text(encoding="utf-8"))
    source = Path(inventory["source_directory"])
    hashes = []
    for entry in inventory["files"]:
        src = source / entry["source"]
        assert hashlib.sha256(src.read_bytes()).hexdigest() == entry["sha256"], src
        if "copied_to" in entry:
            copied = root / entry["copied_to"]
            assert hashlib.sha256(copied.read_bytes()).hexdigest() == entry["sha256"], copied
        hashes.append(entry["sha256"])
    inspection = json.loads((validation / "all_instances" / "inspection.json").read_text(encoding="utf-8"))
    tests = (validation / "pytest.txt").read_text(encoding="utf-8-sig").strip().splitlines()[-1]
    lines = ["# 验证报告", "", "日期：2026-10-03。验证环境：Windows，Python 3.12.7，pytest 7.4.4。", "",
             "## 自动检查", "", f"- 测试结果：`{tests}`。日志见 `pytest.txt`。",
             f"- 原始实例读取验证：{sum(x['valid'] for x in inspection)}/{len(inspection)} 通过；见 `all_instances/inspection.json`。",
             f"- 来源完整性：来源清单中 {len(hashes)} 个文件的 SHA-256 与当前原文件一致，所有登记的复制文件也一致。",
             "- 核心模块、入口、工具和测试完成语法编译检查。", "",
             "## 运行验证", "", "下表直接读取保存的结果 JSON，未把不可行解的罚项目标写成运输成本。耗时仅为本机这次运行的记录。", "",
             "| 验证目录 | 算法 | 迭代 | 目标 | 罚项 | 可行 | 秒 |",
             "|---|---|---:|---:|---:|---|---:|"]
    for directory in ["frozen_comparison", "synthetic_holdout", "original_synthetic_legacy", "original_synthetic_explicit",
                      "original_shenzhen", "original_25", "original_75", "original_200", "generated_20", "converted_txt"]:
        for file in sorted((validation / directory).glob("*.json")):
            raw = json.loads(file.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or "result" not in raw:
                continue
            result = raw["result"]
            seed = raw["search_config"]["seed"]
            lines.append(f"| {directory} / seed={seed} | {result['algorithm']} | {result['iterations']} | {result['objective']:.4f} | {result['penalty']:.4f} | {'是' if result['feasible'] else '否'} | {result['elapsed_seconds']:.2f} |")
    lines += ["", "## 训练与解释", "", "- demo 模型：6 个训练回合、600 次更新，加 1 个续训回合、20 次更新；合计 620 次更新。",
              "- synthetic_smoke 模型：在原 5 客户实例 1、2、3 上执行 6 个训练回合、600 次更新；实例 4 用作固定模型检查。训练和测试均显式使用米坐标、公里/小时速度、米最大里程的解释。",
              "- 固定模型对比使用 0、1、2 三个随机种子；模型冻结和实例重载由测试验证。demo 测试集与训练集相同，仅为流程验证。",
              "- 以上训练预算很小，不能据此声称 RL 普遍优于 ALNS。",
              "- 200 客户只跑了 1 次迭代，验证构造、约束和接口；不是收敛实验。75 客户旧口径只跑了 10 次迭代，25 客户只跑了 20 次。",
              "- legacy 欧氏单位保留旧数值口径；显式米单位测试是一项明确的建模假设，不是从原 JSON 得到的确定单位声明。",
              "- 深圳测试输出包含无人机电池和取货时间窗违约；这是该次搜索结果，不是不可行性证明。具体路线及违约节点见 original_shenzhen 的 JSON。",
              "- 原数据尚未全部进行完整长迭代求解；已全部验证读取，真实求解范围如表所示。", "",
              "## 复核命令", "", "在工程根目录执行：", "", "```powershell", "python -m pytest -q",
              "python main.py inspect --instances data/original --output validation/all_instances",
              "python main.py compare --model models/demo_q_policy.json --iterations 100 --patience 0 --seeds 0 1 2 --output validation/frozen_comparison",
              "python main.py solve --instance 'data/original/算例/200顾客/complex_vrp_data_200_1.json' --iterations 1 --patience 0 --distance-unit m --speed-unit km/h --range-unit m --output validation/original_200",
              "python tools/make_validation_report.py", "```", ""]
    (validation / "验证报告.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Verified source hashes: {len(hashes)}. Report: {validation / '验证报告.md'}")


if __name__ == "__main__":
    main()
