# lns.py
# -*- coding: utf-8 -*-
"""
简单 LNS：固定 destroy + greedy repair，只接受更优解，用于和 ALNS 对比。
"""

import time
import random
from copy import deepcopy

from problem_def import PDPTWInstance      # 实例读取 :contentReference[oaicite:0]{index=0}
from initial_solution import build_initial_solution  # 初始解生成 :contentReference[oaicite:1]{index=1}
from alns_operators import (              # 直接复用已有算子 :contentReference[oaicite:2]{index=2}
    destroy_greedy_customers,
    repair_greedy,
)


def run_lns(data,
            max_iter: int = 200,
            remove_ratio: float = 0.1,
            seed: int = 0):
    """
    纯 LNS:
      - 起点：用同一套 build_initial_solution 生成初始解
      - 邻域：destroy_greedy_customers + repair_greedy
      - 接受准则：只接受更优解（贪心爬山）
    """
    rng = random.Random(seed)

    start_time = time.time()

    # 1) 初始解（和 ALNS 一样）
    cur = build_initial_solution(data)
    cur_cost = cur.objective()
    best = deepcopy(cur)
    best_cost = cur_cost

    print(f"[LNS INIT] cost={cur_cost:.2f}")

    # 2) 迭代
    for it in range(max_iter):

        # 拷贝当前解
        new = deepcopy(cur)

        # --- Destroy ---
        removed = destroy_greedy_customers(new, rng, remove_ratio)

        # --- Repair ---
        if removed:
            repair_greedy(new, removed)

        # --- 评估新解 ---
        new_cost = new.objective()

        # --- 只接受更优解 ---
        if new_cost + 1e-9 < cur_cost:
            cur = new
            cur_cost = new_cost

            if new_cost + 1e-9 < best_cost:
                best = deepcopy(new)
                best_cost = new_cost
                print(f"[LNS BEST] iter={it}, cost={best_cost:.2f}")

        if it % 20 == 0:
            print(f"[LNS] iter={it}, cur={cur_cost:.1f}, best={best_cost:.1f}")

    elapsed = time.time() - start_time
    print(f"[LNS TIME] finished in {elapsed:.2f} seconds")

    return best, best_cost


# 直接运行本文件时的入口（单独测试 LNS）
if __name__ == "__main__":
    data = PDPTWInstance("10客户点-案例\complex_vrp_data_case_4.json")  # 或你自己的实例路径 :contentReference[oaicite:3]{index=3}
    best, best_cost = run_lns(
        data,
        max_iter=200,
        remove_ratio=0.1,
        seed=0
    )
    print("=========== LNS FINAL BEST ===========")
    best.pretty_print()   # 使用 PDPTWState.pretty_print 查看结构和目标 :contentReference[oaicite:4]{index=4}
    print(f"LNS best cost = {best_cost:.4f}")
