# =============================================
# evaluate_gurobi_solution.py
# 将 Gurobi 的解输入 PDPTWState，计算 objective
# =============================================

from problem_def import PDPTWInstance
from pdptw_state import PDPTWState


def evaluate_gurobi_solution(data,
                             tractor_routes,
                             truck_routes,
                             drone_routes):
    """
    用 PDPTWState.objective() 来评估 Gurobi 的解。

    参数：
        data: PDPTWInstance
        tractor_routes: list[list[int]]
        truck_routes:   list[list[int]]
        drone_routes:   list[list[int]]

    返回：
        (state, objective_value)
    """

    state = PDPTWState(data)

    # --- 装入 Tractor 路线 ---
    for rid, path in enumerate(tractor_routes):
        state.routes.append({
            "id": rid,
            "type": "tractor",
            "path": list(path),
        })

    # --- 装入 Truck 路线 ---
    for rid, path in enumerate(truck_routes):
        state.routes.append({
            "id": rid,
            "type": "truck",
            "path": list(path),
        })

    # --- 装入 Drone 路线 ---
    for rid, path in enumerate(drone_routes):
        state.routes.append({
            "id": rid,
            "type": "drone",
            "path": list(path),
        })

    # --- 计算目标值 ---
    objective = state.objective()
    feasible, penalty, detail = state.check_feasibility_full()

    print("====================================")
    print("     PDPTWState 目标值评估（ALNS 视角）")
    print("====================================")
    print(f"目标值（objective） = {objective:.6f}")
    print("------------------------------------")
    print("可行性（feasible） =", feasible)
    print("总罚则（penalty）  =", penalty)
    print("详细罚则（detail） =", detail)
    print("====================================")

    return state, objective


# =============================================
# 示例：在此输入 Gurobi 给出的路径
# =============================================
if __name__ == "__main__":

    data_file = r"5客户点-案例\complex_vrp_data_1.json"
    data = PDPTWInstance(data_file)

    # ---- 这里填写 Gurobi 的解 ----
    tractor = [
        [0, 1, 2, 3, 1, 0]
    ]

    truck = [
        [3, 3]
    ]

    drones = [
        [3, 6, 7, 8, 3],
        [3, 9, 5, 3]
    ]

    evaluate_gurobi_solution(
        data,
        tractor_routes=tractor,
        truck_routes=truck,
        drone_routes=drones,
    )
