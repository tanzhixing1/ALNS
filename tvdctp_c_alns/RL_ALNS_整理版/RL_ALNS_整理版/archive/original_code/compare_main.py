# compare_main.py
# -*- coding: utf-8 -*-

from problem_def import PDPTWInstance
from alns import run_alns
from lns import run_lns

if __name__ == "__main__":
    # print("开始读取数据...")
    # data = PDPTWInstance("pdptw_drones_instance_.json")
    #
    # print("========== 运行 ALNS ==========")
    # best_alns, cost_alns = run_alns(
    #     data,
    #     max_iter=200,
    #     remove_ratio=0.1,
    #     init_temp=1000.0,
    #     cooling=0.9995,
    #     seed=0,
    # )

    print("\n========== 运行 LNS ==========")
    # 注意：这里如果想公平，可以重新 new 一个 instance 或者在 run_lns 里面自己 load JSON
    data2 = PDPTWInstance("25客户点-案例\complex_vrp_data_25_10.json")
    best_lns, cost_lns = run_lns(
        data2,
        max_iter=200,
        remove_ratio=0.1,
        seed=0,
    )

    print("\n========== 对比结果 ==========")
    # print(f"ALNS best cost = {cost_alns:.4f}")
    print(f"LNS  best cost = {cost_lns:.4f}")

    print("\n--- ALNS best solution ---")
    # best_alns.pretty_print()

    print("\n--- LNS best solution ---")
    best_lns.pretty_print()
