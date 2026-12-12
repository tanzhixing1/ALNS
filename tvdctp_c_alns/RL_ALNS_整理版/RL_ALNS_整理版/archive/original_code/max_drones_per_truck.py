from problem_def import PDPTWInstance
from alns import run_alns

ks = [1, 2, 3, 4, 5]   # 每辆卡车最多可挂 k 架无人机
results = {}          # 用来存 k -> best_cost

for k in ks:
    data = PDPTWInstance(r"50顾客\complex_vrp_data_50_4.json")
    data.max_drones_per_truck = k   # 必须在 run_alns 前设置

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
        weight_file=f"rl_log_k{k}/weights.json",
        use_saved_weights=True,
    )

    results[k] = best_cost
    print(f"[DONE] k={k}, best_cost={best_cost:.4f}")

# ===============================
# 统一输出灵敏度分析结果
# ===============================
print("\n===== Sensitivity Analysis: max_drones_per_truck =====")
for k in ks:
    print(f"k = {k:<2d} | best_cost = {results[k]:.4f}")
