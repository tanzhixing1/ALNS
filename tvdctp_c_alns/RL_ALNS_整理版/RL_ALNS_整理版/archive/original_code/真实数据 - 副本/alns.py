# alns.py
# -*- coding: utf-8 -*-
import math
import time
import random
import json
import os
from copy import deepcopy

from initial_solution import build_initial_solution
from problem_def import PDPTWInstance
from pdptw_state import PDPTWState

# 新增：从单独的算子模块导入
from alns_operators import (
    destroy_random_customers,
    destroy_greedy_customers,
    destroy_related_customers,
    destroy_cascade_random,          # 你新增的级联删除算子
    repair_greedy,
    repair_insert_drone_first,
    repair_local_greedy,
    repair_regret,
    repair_insert_drone_multi,
    accept_or_not,
)
from pathlib import Path

# ============================================================
#  小工具：轮盘赌选择算子
# ============================================================
def _roulette_select(weights, rng: random.Random) -> int:
    """
    根据权重做轮盘赌选择，返回索引。
    若权重和 <= 0，则退化成均匀随机。
    """
    total = sum(weights)
    if total <= 0:
        return rng.randrange(len(weights))
    x = rng.random() * total
    acc = 0.0
    for i, w in enumerate(weights):
        acc += w
        if x <= acc:
            return i
    return len(weights) - 1


# ============================================================
#  新增：权重保存 / 读取函数
# ============================================================
def save_operator_weights(destroy_weights,
                          repair_weights,
                          filename: str = "alns_weights.json") -> None:
    """
    将当前 destroy / repair 算子权重保存到文件（JSON）。
    仅保存权重向量，后续 run_alns 会自动按长度检查。
    """
    data = {
        "destroy_weights": list(map(float, destroy_weights)),
        "repair_weights": list(map(float, repair_weights)),
    }
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_operator_weights(n_destroy: int,
                          n_repair: int,
                          filename: str = "alns_weights.json"):
    """
    从文件读取 destroy / repair 算子权重。
    若文件不存在、格式错误或长度与当前算子数量不匹配，则返回 (None, None)。
    """
    if not os.path.exists(filename):
        return None, None

    try:
        with open(filename, "r", encoding="utf-8") as f:
            data = json.load(f)
        dw = data.get("destroy_weights")
        rw = data.get("repair_weights")
        if (not isinstance(dw, list)) or (not isinstance(rw, list)):
            return None, None
        if len(dw) != n_destroy or len(rw) != n_repair:
            # 算子数量或顺序变化时，安全起见不用旧权重
            return None, None
        dw = [float(x) for x in dw]
        rw = [float(x) for x in rw]
        return dw, rw
    except Exception:
        # 任何异常都视为读取失败
        return None, None


# ============================================================
#  ALNS 主循环
# ============================================================
def run_alns(data,
             max_iter: int = 500,          # 总上限回合数 n
             remove_ratio: float = 0.2,
             init_temp: float = 1000.0,
             cooling: float = 0.9995,
             seed: int = 0,
             reaction_factor: float = 0.2,  # a：权重更新反应系数
             segment_length: int = 50,      # 每多少次迭代更新一次算子权重
             max_no_improve: int = 100,     # k：连续多少回合不更新全局最优就终止
             weight_file: str = "alns_weights.json",  # <<< 新增：权重文件名
             use_saved_weights: bool = True           # <<< 新增：是否尝试读取历史权重
             ):

    start_time = time.time()   # <<<===== 开始计时

    rng = random.Random(seed)

    # --- Destroy / Repair 算子列表 ---
    destroy_ops = [
        lambda s, r: destroy_random_customers(s, r, remove_ratio),
        lambda s, r: destroy_cascade_random(s, r, remove_ratio),   # <<< 新的
        lambda s, r: destroy_greedy_customers(s, r, remove_ratio),
        lambda s, r: destroy_related_customers(s, r, remove_ratio),
    ]

    repair_ops = [
        lambda s, removed, r: repair_greedy(s, removed, r),
        lambda s, removed, r: repair_insert_drone_first(s, removed, r),
        lambda s, removed, r: repair_local_greedy(s, removed, r),
        lambda s, removed, r: repair_regret(s, removed, r),
        lambda s, removed, r: repair_insert_drone_multi(
            s, removed, r,
            max_stops_per_drone=4,
            energy_limit=13.8
        ),
    ]

    n_d = len(destroy_ops)
    n_r = len(repair_ops)

    # --- ALNS 权重 & 评分结构 ---
    destroy_weights = [1.0] * n_d
    repair_weights = [1.0] * n_r

    # 尝试从历史文件加载权重
    if use_saved_weights:
        loaded_dw, loaded_rw = load_operator_weights(n_d, n_r, filename=weight_file)
        if (loaded_dw is not None) and (loaded_rw is not None):
            destroy_weights = loaded_dw
            repair_weights = loaded_rw
            print(f"[ALNS] Loaded operator weights from '{weight_file}'.")
        else:
            print(f"[ALNS] Use default operator weights (no valid '{weight_file}' found).")

    destroy_scores = [0.0] * n_d
    repair_scores = [0.0] * n_r

    destroy_counts = [1e-9] * n_d  # 防止除 0
    repair_counts = [1e-9] * n_r

    # 算子得分规则（经典设置：σ1 > σ2 > σ3）
    sigma_best = 6.0      # 产生了新的全局最优
    sigma_better = 3.0    # 被接受且优于当前解
    sigma_worse = 1.0     # 被接受但劣于当前解

    # --- 1. 初始解 ---
    t0 = time.time()
    cur = build_initial_solution(data)
    t1 = time.time()
    print(f"[TIME] Build initial solution(Greedy) {t1 - t0:.2f} seconds")

    cur_cost = cur.objective()
    best = deepcopy(cur)
    best_cost = cur_cost

    temp = init_temp

    print(f"[INIT] cost={cur_cost:.2f}")
    # 如需要查看初始结构，可解开注释
    # best.pretty_print()

    # 记录：连续未改进全局最优的迭代次数
    no_improve = 0
    it = 0

    # ==========================
    #  主循环：双重结束条件
    #  1) it >= max_iter
    #  2) no_improve >= max_no_improve
    # ==========================
    while it < max_iter and no_improve < max_no_improve:

        # 复制当前解
        new = deepcopy(cur)

        # --- 2. Destroy：按权重做轮盘赌选一个 destroy 算子 ---
        didx = _roulette_select(destroy_weights, rng)
        destroy = destroy_ops[didx]
        removed = destroy(new, rng)

        # --- 3. Repair：按权重做轮盘赌选一个 repair 算子 ---
        ridx = _roulette_select(repair_weights, rng)
        repair = repair_ops[ridx]
        if removed:
            repair(new, removed, rng)

        # --- 4. Compute new objective ---
        new_cost = new.objective()

        # --- 5. Acceptance（SA） ---
        accepted = False
        old_cur_cost = cur_cost  # <<< 先缓存“旧的当前解成本”
        if accept_or_not(cur_cost, new_cost, temp, rng):
            cur = new
            cur_cost = new_cost
            accepted = True

        # --- 6. 更新全局最优 & 统计“无改进回合数” ---
        improved_global = False
        if new_cost + 1e-9 < best_cost:
            best = deepcopy(new)
            best_cost = new_cost
            improved_global = True
            no_improve = 0
            print(f"[BEST] iter={it}, cost={best_cost:.2f}")
        else:
            no_improve += 1

        # --- 7. 根据本轮结果给算子打分（作用在 destroy + repair 上） ---
        score = 0.0
        if improved_global:
            score = sigma_best
        elif accepted and new_cost + 1e-9 < old_cur_cost + 1e-9:
            # 新解优于“原来的当前解”
            score = sigma_better
        elif accepted and new_cost >= old_cur_cost - 1e-9:
            score = sigma_worse
        # 否则 score = 0，不加分

        destroy_scores[didx] += score
        destroy_counts[didx] += 1.0
        repair_scores[ridx] += score
        repair_counts[ridx] += 1.0

        # --- 8. 定期基于反应系数 a 更新算子权重 ---
        if (it + 1) % segment_length == 0:
            for i in range(n_d):
                avg = destroy_scores[i] / destroy_counts[i] if destroy_counts[i] > 0 else 0.0
                destroy_weights[i] = (1.0 - reaction_factor) * destroy_weights[i] + reaction_factor * avg
                destroy_scores[i] = 0.0
                destroy_counts[i] = 1e-9

            for i in range(n_r):
                avg = repair_scores[i] / repair_counts[i] if repair_counts[i] > 0 else 0.0
                repair_weights[i] = (1.0 - reaction_factor) * repair_weights[i] + reaction_factor * avg
                repair_scores[i] = 0.0
                repair_counts[i] = 1e-9

        # --- 9. Cooling ---
        temp *= cooling

        if it % 20 == 0:
            print(
                f"iter={it}, cur={cur_cost:.1f}, best={best_cost:.1f}, "
                f"temp={temp:.2f}, no_improve={no_improve}"
            )

        it += 1

    end_time = time.time()
    elapsed = end_time - start_time
    print(f"[TIME] ALNS finished in {elapsed:.2f} seconds "
          f"(iter={it}, no_improve={no_improve})")

    # --- 10. 运行结束后保存算子权重 ---
    try:
        save_operator_weights(destroy_weights, repair_weights, filename=weight_file)
        print(f"[ALNS] Operator weights saved to '{weight_file}'.")
    except Exception as e:
        print(f"[ALNS] Failed to save operator weights: {e}")

    return best, best_cost


def make_weight_file(instance_path: str, root_dir: str) -> str:
    """
    instance_path: 例如 r"5顾客\pdptw_drones_instance_001.json"
    root_dir:      例如 r"rl_log_55"
    返回：root_dir/instance_path （并自动创建中间目录）
    """
    inst = Path(instance_path)
    out = Path(root_dir) / inst.parent / (inst.name)   # 权重文件名=实例文件名
    out.parent.mkdir(parents=True, exist_ok=True)
    return str(out)


if __name__ == "__main__":
    start = time.time()

    instance_path = r"深圳数据_灵敏度分析\Pdptw_SZ_DC_7_005.json"
    data = PDPTWInstance(instance_path)

    weight_file = make_weight_file(instance_path, root_dir=r"rl_log")

    # 如果你希望“有文件才加载”，可以用这一行：
    use_saved = os.path.exists(weight_file)

    best, best_cost = run_alns(
        data,
        max_iter=1000,
        remove_ratio=0.2,
        init_temp=1000.0,
        cooling=0.9995,
        seed=0,
        reaction_factor=0.2,
        segment_length=50,
        max_no_improve=100,
        weight_file=weight_file,
        use_saved_weights=use_saved,   # 或者你坚持 True 也行
    )

    end = time.time()
    print("=========== FINAL BEST ===========")
    best.pretty_print()
    print(f"Total running time: {end - start:.2f} seconds")
    print(f"Best cost = {best_cost:.4f}")
