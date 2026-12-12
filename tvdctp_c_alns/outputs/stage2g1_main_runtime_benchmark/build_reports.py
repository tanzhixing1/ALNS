from __future__ import annotations

import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


HERE = Path(__file__).resolve().parent
RAW = HERE / "raw"

RUNS = [
    (20, RAW / "iter20_observer.json", 326.2239928999916, "observer main wall"),
    (100, RAW / "iter100_observer.json", 2742.0024535, "PowerShell process wall"),
    (300, RAW / "iter300_observer.json", 5519.072156, "PowerShell process wall"),
]

ACTIONS = [
    (0, "random_customer_removal", "best_mode_repair", "Random", "Global"),
    (1, "random_customer_removal", "greedy_van_repair", "Random", "Local"),
    (2, "random_customer_removal", "regret_repair", "Random", "Regret"),
    (3, "random_customer_removal", "cascade_repair", "Random", "Cascade"),
    (4, "greedy_removal", "best_mode_repair", "Greedy", "Global"),
    (5, "greedy_removal", "greedy_van_repair", "Greedy", "Local"),
    (6, "greedy_removal", "regret_repair", "Greedy", "Regret"),
    (7, "greedy_removal", "cascade_repair", "Greedy", "Cascade"),
    (8, "related_customer_removal", "best_mode_repair", "Related", "Global"),
    (9, "related_customer_removal", "greedy_van_repair", "Related", "Local"),
    (10, "related_customer_removal", "regret_repair", "Related", "Regret"),
    (11, "related_customer_removal", "cascade_repair", "Related", "Cascade"),
    (12, "cascade_aware_removal", "best_mode_repair", "Cascade", "Global"),
    (13, "cascade_aware_removal", "greedy_van_repair", "Cascade", "Local"),
    (14, "cascade_aware_removal", "regret_repair", "Cascade", "Regret"),
    (15, "cascade_aware_removal", "cascade_repair", "Cascade", "Cascade"),
]


def load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def percentile(values: list[float], percent: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    position = (len(ordered) - 1) * percent / 100.0
    lower = int(math.floor(position))
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def f(value: float, digits: int = 3) -> str:
    return f"{float(value):.{digits}f}"


def write(path: str, text: str) -> None:
    (HERE / path).write_text(text.rstrip() + "\n", encoding="utf-8")


def csv_write(path: str, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    with (HERE / path).open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def pair_stats(run: dict[str, Any], destroy: str, repair: str) -> dict[str, Any]:
    return run["profile"].get("operator_pairs", {}).get(
        f"{destroy}::{repair}", {}
    )


def repair_calls(run: dict[str, Any], action_id: int | None = None, name: str | None = None):
    rows = run["repair_calls"]
    if action_id is not None:
        rows = [row for row in rows if int(row["action_id"]) == action_id]
    if name is not None:
        rows = [row for row in rows if row["repair"] == name]
    return rows


def run_stats(requested: int, run: dict[str, Any], wall: float, wall_scope: str):
    regret = repair_calls(run, name="regret_repair")
    durations = [float(row["repair_seconds"]) for row in regret]
    total = sum(durations)
    longest = max(regret, key=lambda row: float(row["repair_seconds"]))
    return {
        "requested": requested,
        "actual": int(run["actual_iterations"]),
        "early": bool(run["early_stop_triggered"]),
        "wall": wall,
        "wall_scope": wall_scope,
        "solver": float(run["solver_runtime_seconds"]),
        "initial": float(run["phase_timings"]["t_initial_solution_total"]),
        "objective": float(run["best_objective"]),
        "feasible": bool(run["final_feasible"]),
        "violations": len(run["final_violations"]),
        "regret_calls": len(regret),
        "regret_total": total,
        "regret_share": total / float(run["solver_runtime_seconds"]),
        "regret_mean": total / len(regret),
        "regret_p50": percentile(durations, 50),
        "regret_p90": percentile(durations, 90),
        "regret_p95": percentile(durations, 95),
        "longest": longest,
        "fingerprint": run["final_state_fingerprint"],
    }


loaded = [(requested, load(path), wall, scope) for requested, path, wall, scope in RUNS]
stats = [run_stats(*item) for item in loaded]

write(
    "00_environment.md",
    """# Environment

- Benchmark date: 2026-07-22 (Asia/Shanghai)
- OS: Windows 10 Home China, version 2009, 64-bit
- CPU: 13th Gen Intel(R) Core(TM) i5-13500H; 1 package; 16 logical processors
- Physical memory: 16,907,100,160 bytes (15.74 GiB)
- Python: 3.12.13
- Interpreter: `C:\\Users\\19088\\.cache\\codex-runtimes\\codex-primary-runtime\\dependencies\\python\\python.exe`
- pytest available in that interpreter: 9.1.1
- PyCharm Debug: NO
- Concurrent pytest/main/high-load Python benchmark: NO
- Pre-run process note: one idle inaccessible `python.exe` host stub was visible at 32 KiB and 0 CPU seconds; it was not a pytest/main/benchmark. Each formal benchmark otherwise used one Python process, serially.
- Formal run order: warm-up, 20, 100, 300-request; never parallel.

The PATH-default `.agent-reach-venv` Python lacked project dependencies and was not used. A rejected `matplotlib` install attempt made no changes; read-only source inspection confirmed `evaluation.py` uses Pillow rather than matplotlib, and the bundled interpreter completed the real main normally.
""",
)

write(
    "01_git_gate.md",
    """# Git Gate

- Required HEAD: `0a92facae24bf8e1a06d57c3585e122b5d58c21c`
- Actual initial HEAD: `0a92facae24bf8e1a06d57c3585e122b5d58c21c`
- Initial log: `0a92fac perf: share candidate evaluation context`
- Initial tracked diff: empty
- Initial staged diff: empty
- Pre-existing untracked evidence: only `tvdctp_c_alns/outputs/stage2g1_shared_evaluation_context/`, explicitly allowed by the request

Result: **PASS**. No protected historical audit directory was modified or removed.
""",
)

write(
    "02_cli_and_warmup.md",
    """# CLI and Warm-up

`main.py --help` confirmed the formal spelling is `--operator-mode {paper_mode,extended_mode}`. Every formal command explicitly passed `--operator-mode paper_mode`; `--operator_mode` was not used.

The source registry was inspected, not reconstructed from memory:

- paper destroy operators: 4
- paper repair operators: 4
- paper action count: 16
- paper action IDs: 0 through 15
- registry fingerprint: `08a24ddd74d3d05577f7673df93d8f302b78f3f65d806c91d19e5a67c55d71a1`
- Regret action IDs: 2, 6, 10, 14

Warm-up used the real `main.py` with 10 orders/customers, 1 container, 2 transshipments, 2 iterations, seed 42, and explicit paper mode. It exited 0, produced readable output, reported objective 814.754686, `Feasible=True`, no violations, and no Context exception. Its 1.144-second outer runtime is excluded from all benchmark results.
""",
)

for index, (name, stat, run) in enumerate(
    zip(("03_iter20_result.md", "04_iter100_result.md", "05_iter300_result.md"), stats, [item[1] for item in loaded])
):
    action_counts = Counter(int(row["action_id"]) for row in run["history"])
    longest = stat["longest"]
    early_text = "YES" if stat["early"] else "NO"
    note = ""
    if stat["requested"] == 300:
        note = "\nREQUESTED ITERATIONS = 300\n\nACTUAL ITERATIONS = 161\n\nEARLY STOP = YES (`max_no_improve=100`)\n\nFULL 300-ITERATION WALL TIME NOT CLAIMED.\n"
    write(
        name,
        f"""# {stat['requested']}-Iteration Request Result

- Exit code: 0
- Requested iterations: {stat['requested']}
- Actual iterations: {stat['actual']}
- Early stop: {early_text}
- No-improve counter at return: {run['no_improve_counter']}
- Wall-clock: {f(stat['wall'], 6)} s ({f(stat['wall']/60, 6)} min); scope: {stat['wall_scope']}
- Observer main wall: {f(run['main_wall_seconds_observer'], 6)} s
- Solver runtime: {f(stat['solver'], 6)} s ({f(stat['solver']/60, 6)} min)
- Initial solution phase: {f(stat['initial'], 6)} s
- Wall / actual iteration: {f(stat['wall']/stat['actual'], 6)} s
- Solver / actual iteration: {f(stat['solver']/stat['actual'], 6)} s
- Regret calls: {stat['regret_calls']}
- Regret total: {f(stat['regret_total'], 6)} s ({f(stat['regret_total']/60, 6)} min)
- Regret share of solver: {f(stat['regret_share']*100, 4)}%
- Regret mean / P50 / P90 / P95: {f(stat['regret_mean'], 6)} / {f(stat['regret_p50'], 6)} / {f(stat['regret_p90'], 6)} / {f(stat['regret_p95'], 6)} s
- Longest Regret: {f(longest['repair_seconds'], 6)} s at iteration {longest['iteration']}, action {longest['action_id']}, unassigned_before={longest['unassigned_before']}, candidates={longest['candidate_count']}
- Best objective: {f(stat['objective'], 12)}
- Final feasible: {stat['feasible']}
- Violations: {stat['violations']}
- Final unassigned: {run['final_unassigned']}
- Final State fingerprint: `{stat['fingerprint']}`
- Operator mode values in history: `paper_mode` only
- Action ID range: {min(action_counts)} through {max(action_counts)}; all are within 0–15
- Action counts: {', '.join(f'{key}:{action_counts.get(key, 0)}' for key in range(16))}
- Evaluation Context: active_end={run['profile']['evaluation_context_active']}, built={run['profile']['evaluation_contexts_built']}, closed={run['profile']['evaluation_contexts_closed']}
{note}
Timing note: the 20-run PowerShell session result was not retained by the first session handoff, so its wall is the observer's `perf_counter` span around real `main.py`. The 100 and 300-request walls are the retained PowerShell process-wall Stopwatches and include interpreter teardown.
""",
    )

action_rows: list[dict[str, Any]] = []
action_md = [
    "# Action Runtime Breakdown",
    "",
    "`pair_total_seconds` is the production profile's full operator-pair span. Repair columns are observer repair-phase timings; they are the only available per-call distribution and are not mislabeled as full-pair time.",
    "",
]
for requested, run, _, _ in loaded:
    action_md += [
        f"## Requested {requested} / actual {run['actual_iterations']}",
        "",
        "| Action | Destroy | Repair | Calls | Pair total s | Repair total s | Repair mean s | Repair max s |",
        "|---:|---|---|---:|---:|---:|---:|---:|",
    ]
    for action_id, destroy, repair, destroy_display, repair_display in ACTIONS:
        calls = repair_calls(run, action_id=action_id)
        durations = [float(row["repair_seconds"]) for row in calls]
        pair = pair_stats(run, destroy, repair)
        row = {
            "requested_iterations": requested,
            "actual_iterations": run["actual_iterations"],
            "action_id": action_id,
            "destroy": destroy,
            "repair": repair,
            "display": f"{destroy_display} x {repair_display}",
            "calls": len(calls),
            "pair_total_seconds": float(pair.get("total_runtime", 0.0)),
            "repair_total_seconds": sum(durations),
            "repair_mean_seconds": sum(durations) / len(durations) if durations else 0.0,
            "repair_max_seconds": max(durations) if durations else 0.0,
        }
        action_rows.append(row)
        action_md.append(
            f"| {action_id} | {destroy_display} | {repair_display} | {row['calls']} | {f(row['pair_total_seconds'])} | {f(row['repair_total_seconds'])} | {f(row['repair_mean_seconds'])} | {f(row['repair_max_seconds'])} |"
        )
    action_md.append("")
write("06_action_runtime_breakdown.md", "\n".join(action_md))
csv_write("06a_action_runtime_breakdown.csv", list(action_rows[0]), action_rows)

regret_rows: list[dict[str, Any]] = []
regret_md = [
    "# Regret Runtime Breakdown",
    "",
    "The fixed paper registry maps Regret to actions 2 (Random), 6 (Greedy), 10 (Related), and 14 (Cascade).",
    "",
]
for requested, run, _, _ in loaded:
    regret_md += [
        f"## Requested {requested} / actual {run['actual_iterations']}",
        "",
        "| Action | Destroy x Regret | Calls | Total s | Mean s | P50 s | P90 s | P95 s | Max s |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for action_id in (2, 6, 10, 14):
        spec = ACTIONS[action_id]
        calls = repair_calls(run, action_id=action_id)
        durations = [float(row["repair_seconds"]) for row in calls]
        row = {
            "requested_iterations": requested,
            "actual_iterations": run["actual_iterations"],
            "action_id": action_id,
            "destroy": spec[1],
            "repair": "regret_repair",
            "calls": len(calls),
            "total_seconds": sum(durations),
            "mean_seconds": sum(durations) / len(durations) if durations else 0.0,
            "p50_seconds": percentile(durations, 50),
            "p90_seconds": percentile(durations, 90),
            "p95_seconds": percentile(durations, 95),
            "max_seconds": max(durations) if durations else 0.0,
        }
        regret_rows.append(row)
        regret_md.append(
            f"| {action_id} | {spec[3]} x Regret | {row['calls']} | {f(row['total_seconds'])} | {f(row['mean_seconds'])} | {f(row['p50_seconds'])} | {f(row['p90_seconds'])} | {f(row['p95_seconds'])} | {f(row['max_seconds'])} |"
        )
    overall = repair_calls(run, name="regret_repair")
    longest = max(overall, key=lambda row: float(row["repair_seconds"]))
    regret_md += [
        "",
        f"Overall calls={len(overall)}, total={f(sum(float(row['repair_seconds']) for row in overall), 6)} s, share={f(sum(float(row['repair_seconds']) for row in overall)/float(run['solver_runtime_seconds'])*100, 4)}% of solver.",
        f"Slowest call: action {longest['action_id']}, iteration {longest['iteration']}, {f(longest['repair_seconds'], 6)} s, unassigned_before={longest['unassigned_before']}, candidates={longest['candidate_count']}.",
        "",
    ]
write("07_regret_runtime_breakdown.md", "\n".join(regret_md))
csv_write("07a_regret_runtime_breakdown.csv", list(regret_rows[0]), regret_rows)

write(
    "08_result_feasibility_and_outputs.md",
    """# Result Feasibility and Output Audit

| Request | Actual | Summary | History rows | Final feasible | Violations | Final State fingerprint |
|---:|---:|---|---:|---|---:|---|
"""
    + "\n".join(
        f"| {stat['requested']} | {stat['actual']} | readable | {stat['actual']} | {stat['feasible']} | {stat['violations']} | `{stat['fingerprint']}` |"
        for stat in stats
    )
    + """

Every run directory contains readable `summary.txt`, `history.csv`, `route_plan_detail.txt`, `route_plan_detail.csv`, `load_timeline.md`, `convergence.png`, `routes.png`, and `route_load_timeline.png`. Final feasibility came from the canonical checker executed by the production solver/evaluation path; the observer added no objective or checker calls.

Context and control-flow audit:

- evaluation Context active at return: 0 for all formal runs
- Context build/close counts: equal for all formal runs
- RemovalStructuralContext: no assertion/contract exception from the solver's per-iteration boundary checks
- history operator mode: only `paper_mode`
- history action IDs: only 0–15
- operator reroll: no runtime evidence
- action masking: no runtime evidence
- silent `extended_mode` switch: no runtime evidence
- cross-operator fallback: no runtime evidence; source contains generic stable-value/local-candidate helpers named “fallback”, but they are not an operator-mode fallback, reroll, or replacement of the selected paper action
- global optimum claim: none
""",
)

comparison_rows = []
for stat in stats:
    comparison_rows.append(
        {
            "requested_iterations": stat["requested"],
            "actual_iterations": stat["actual"],
            "early_stop": "YES" if stat["early"] else "NO",
            "wall_seconds": stat["wall"],
            "wall_minutes": stat["wall"] / 60,
            "solver_seconds": stat["solver"],
            "solver_minutes": stat["solver"] / 60,
            "wall_seconds_per_actual_iteration": stat["wall"] / stat["actual"],
            "solver_seconds_per_actual_iteration": stat["solver"] / stat["actual"],
            "regret_calls": stat["regret_calls"],
            "regret_total_seconds": stat["regret_total"],
            "regret_total_minutes": stat["regret_total"] / 60,
            "regret_share_of_solver": stat["regret_share"],
            "best_objective": stat["objective"],
            "feasible": stat["feasible"],
            "violations": stat["violations"],
        }
    )
csv_write("09a_iteration_runtime_comparison.csv", list(comparison_rows[0]), comparison_rows)

s20, s100, s300 = stats
write(
    "09_iteration_runtime_comparison.md",
    f"""# Iteration Runtime Comparison

| Requested | Actual | Early stop | Wall min | Solver min | Wall sec/actual | Regret calls | Regret min | Regret share | Best objective | Feasible |
|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---|
| 20 | {s20['actual']} | NO | {f(s20['wall']/60)} | {f(s20['solver']/60)} | {f(s20['wall']/s20['actual'])} | {s20['regret_calls']} | {f(s20['regret_total']/60)} | {f(s20['regret_share']*100)}% | {f(s20['objective'], 6)} | True |
| 100 | {s100['actual']} | NO | {f(s100['wall']/60)} | {f(s100['solver']/60)} | {f(s100['wall']/s100['actual'])} | {s100['regret_calls']} | {f(s100['regret_total']/60)} | {f(s100['regret_share']*100)}% | {f(s100['objective'], 6)} | True |
| 300 | {s300['actual']} | YES | {f(s300['wall']/60)} | {f(s300['solver']/60)} | {f(s300['wall']/s300['actual'])} | {s300['regret_calls']} | {f(s300['regret_total']/60)} | {f(s300['regret_share']*100)}% | {f(s300['objective'], 6)} | True |

- 20→100: requested iterations ×5; actual iterations ×5; measured wall ×{f(s100['wall']/s20['wall'], 3)}; solver ×{f(s100['solver']/s20['solver'], 3)}; Regret calls 5→28 and Regret total ×{f(s100['regret_total']/s20['regret_total'], 3)}.
- 100→300 request: actual iterations 100→161 (×1.61), because max-no-improve early stop fired; wall ×{f(s300['wall']/s100['wall'], 3)}, solver ×{f(s300['solver']/s100['solver'], 3)}, Regret calls 28→52.
- Runtime is **not approximately linear** over these single runs. Wall seconds/actual iteration changed from {f(s20['wall']/20, 3)} to {f(s100['wall']/100, 3)} to {f(s300['wall']/161, 3)}.
- Primary cause: Regret selection count and the candidate/State complexity of each selected Regret action. The distribution is long-tailed (100-run max 572.661 s; 161-run max 717.466 s), while interpreter teardown and independent-process load add outer-wall variance.
- Best objective improved from {f(s20['objective'], 6)} at 20 iterations to {f(s100['objective'], 6)} by 100, then remained unchanged through the 161-iteration early stop. This is not a global-optimum claim.

ALNS iterations do not have equal cost. A 20-iteration wall cannot be linearly extrapolated to 300; Regret frequency and the complexity of the current State materially affect total time.
""",
)

write(
    "10_historical_comparison.md",
    f"""# Historical Stage 2E.1 Comparison

Historical evidence was checked before any speedup claim:

- Historical commit: `760e3bc445b04fd2673c81774c90d30422f890df`
- Historical configuration: 20 orders, 20 customers, 2 containers, 2 transshipments, seed 42, explicit paper mode
- Historical requested/actual: 80/80; early stop not triggered
- Historical external wall: 2776.331018 s
- Historical solver: 2075.463097 s
- Historical timing scope: true `main.py` process wall plus solver-reported runtime; no persisted phase breakdown
- Current commit: `0a92facae24bf8e1a06d57c3585e122b5d58c21c`
- Current runs: 20/20, 100/100, and 300 requested / 161 actual early stop

Counts, seed, and mode match, but the commit, actual iteration count, run length, observer, and outer teardown scope do not all match. Therefore:

**HISTORICAL REFERENCE ONLY — NOT AN APPLES-TO-APPLES SPEEDUP.**

No Stage 2G.1 main-level speedup percentage is claimed. The Stage 2G.1 Heavy Regret microbenchmark improvement (15.63%) is not transferred to main runtime.
""",
)

scope_lines = [
    ("Production changed", "NO"),
    ("Tests changed", "NO"),
    ("Config changed", "NO"),
    ("Default mode changed", "NO"),
    ("Operator weights changed", "NO"),
    ("Early-stop changed", "NO"),
    ("Candidate generation changed", "NO"),
    ("Regret changed", "NO"),
    ("Objective changed", "NO"),
    ("Checker changed", "NO"),
    ("Timing changed", "NO"),
    ("State.copy changed", "NO"),
    ("Evaluation Context changed", "NO"),
    ("RNG changed", "NO"),
    ("Approximation introduced", "NO"),
    ("Stage 2G.2 implemented", "NO"),
    ("Stage 2G.3 implemented", "NO"),
    ("PPO/RL implemented", "NO"),
    ("Benchmark outputs created", "YES"),
    ("Commit created", "NO"),
]
write(
    "11_scope_diff_review.md",
    "# Scope Diff Review\n\n"
    + "\n".join(f"- {key}: **{value}**" for key, value in scope_lines)
    + "\n\nThe only new files are untracked benchmark observer/evidence/report artifacts under this directory. No tracked production, test, or configuration file changed.",
)

gates = [
    ("HEAD is Stage 2G.1 commit", "PASS", "exact SHA matches"),
    ("Initial tracked/staged diff clean", "PASS", "both empty"),
    ("CLI parameter confirmed", "PASS", "--operator-mode"),
    ("paper_mode explicitly enabled", "PASS", "all commands/history"),
    ("Warm-up passed", "PASS", "exit 0, readable, feasible"),
    ("20 request completed", "PASS", "20/20"),
    ("20 final feasible", "PASS", "violations=0"),
    ("100 request completed", "PASS", "100/100"),
    ("100 final feasible", "PASS", "violations=0"),
    ("300 executed or explicit stop", "PASS", "300 requested; early stop at 161"),
    ("Actual iterations recorded", "PASS", "20, 100, 161"),
    ("Early-stop status recorded", "PASS", "NO, NO, YES"),
    ("Wall-clock recorded", "PASS", "observer/PowerShell scope disclosed"),
    ("Solver time recorded", "PASS", "all runs"),
    ("Action counts recorded", "PASS", "all 16 registry rows"),
    ("Regret calls/time recorded", "PASS", "IDs 2/6/10/14"),
    ("Longest Regret recorded", "PASS", "iteration/action/state complexity"),
    ("Action IDs only 0–15", "PASS", "history scan"),
    ("No Context leak", "PASS", "active=0; built=closed"),
    ("Canonical checker passed", "PASS", "all final states"),
    ("Violations zero", "PASS", "all final states"),
    ("Historical comparison wording", "PASS", "not apples-to-apples"),
    ("No production/test change", "PASS", "tracked diff empty"),
    ("No Stage 2G.2 work", "PASS", "scope review"),
    ("No approximation", "PASS", "scope review"),
]
write(
    "12_gate_decision.md",
    "# Gate Decision\n\n| Gate | Result | Evidence |\n|---|---|---|\n"
    + "\n".join(f"| {gate} | **{result}** | {evidence} |" for gate, result, evidence in gates)
    + """

## Decision

STAGE 2G.1 POST-OPTIMIZATION MAIN BENCHMARK COMPLETE

20-CUSTOMER / 2-CONTAINER PAPER-MODE RUNTIME MEASURED

ITER20 PASS

ITER100 PASS

ITER300 REQUEST ACCEPTED

EARLY STOP TRIGGERED AT 161

FULL 300-ITERATION WALL TIME NOT CLAIMED

FINAL SOLUTIONS CANONICALLY FEASIBLE

REGRET RUNTIME SHARE MEASURED

NO PRODUCTION CHANGE

NO_COMMIT_REQUIRED

STAGE 2G.2 REMAINS READY

STAGE 2G.3 HELD

STAGE 3 HELD
""",
)

write(
    "README.md",
    """# Stage 2G.1R Main Runtime Benchmark

Status: **COMPLETE**.

This directory contains the real-main runtime evidence for the current-code **20-customer / 2-container generated-instance benchmark**. It is not a reproduction of the paper's original 20-customer data set.

Key result: 20/20 and 100/100 completed; the 300 request legally early-stopped at 161 iterations with `max_no_improve=100`. All final states were canonically feasible with zero violations, all history remained paper mode with action IDs 0–15, and no Context leak was observed.

Required artifacts `00_environment.md` through `12_gate_decision.md`, plus the three `*a.csv` machine-readable summaries, are present. Raw observer JSON and normal main outputs are retained locally in this directory.

No production/test/config change and no commit were created. Stage 2G.2 remains READY; Stage 2G.3 and Stage 3 remain HELD.

`NO_COMMIT_REQUIRED`
""",
)

print(json.dumps({"reports": 16, "csv_rows": {"action": len(action_rows), "regret": len(regret_rows), "comparison": len(comparison_rows)}}))
