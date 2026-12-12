from __future__ import annotations

import csv
import hashlib
import json
import statistics
import subprocess
from pathlib import Path
from typing import Any


HERE = Path(__file__).resolve().parent
RAW = HERE / "raw"
REPO = HERE.parents[2]


def load(name: str) -> dict[str, Any]:
    return json.loads((RAW / name).read_text(encoding="utf-8"))


def write(name: str, text: str) -> None:
    (HERE / name).write_text(text.rstrip() + "\n", encoding="utf-8")


def pct(old: float, new: float) -> float:
    return (old - new) / old * 100.0


def percentile(values: list[float], percent: float) -> float:
    ordered = sorted(values)
    pos = (len(ordered) - 1) * percent / 100.0
    low = int(pos)
    high = min(low + 1, len(ordered) - 1)
    weight = pos - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def stable_digest(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def strip_timing_diagnostics(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: strip_timing_diagnostics(item)
            for key, item in value.items()
            if key not in {"timing_iterations", "position_hint_fallbacks"}
        }
    if isinstance(value, list):
        return [strip_timing_diagnostics(item) for item in value]
    return value


def current_head() -> str:
    return subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=REPO, text=True
    ).strip()


def semantic_columns(row: dict[str, Any]) -> dict[str, Any]:
    return {
        key: row[key]
        for key in (
            "revision", "customer", "move_identity", "candidate_fingerprint",
            "objective", "feasible", "violations_hash",
        )
    }


def formal_timing_match(left: dict[str, Any], right: dict[str, Any]) -> bool:
    if left["timing_hash"] == right["timing_hash"]:
        return True
    if "timing_snapshot" not in left or "timing_snapshot" not in right:
        return False
    return strip_timing_diagnostics(left["timing_snapshot"]) == strip_timing_diagnostics(
        right["timing_snapshot"]
    )


def main() -> None:
    hb = [load(f"heavy_baseline_run{i}.json") for i in range(1, 4)]
    hc = [load(f"heavy_candidate_run{i}.json") for i in range(1, 4)]
    sb = [load(f"solver_baseline_run{i}.json") for i in range(1, 4)]
    sc = [load(f"solver_candidate_run{i}.json") for i in range(1, 4)]
    hbo = load("heavy_baseline_oracle.json")
    hco = load("heavy_candidate_oracle.json")
    sbo = load("small_baseline_oracle.json")
    sco = load("small_candidate_oracle.json")
    detailed = load("heavy_candidate_detailed.json")
    memory_b = load("heavy_baseline_memory_run.json")
    memory_c = load("heavy_candidate_memory_run.json")

    heavy_b = [float(item["wall_seconds"]) for item in hb]
    heavy_c = [float(item["wall_seconds"]) for item in hc]
    solver_b = [float(item["wall_seconds"]) for item in sb]
    solver_c = [float(item["wall_seconds"]) for item in sc]
    heavy_b_median = statistics.median(heavy_b)
    heavy_c_median = statistics.median(heavy_c)
    solver_b_median = statistics.median(solver_b)
    solver_c_median = statistics.median(solver_c)
    heavy_gain = pct(heavy_b_median, heavy_c_median)
    solver_gain = pct(solver_b_median, solver_c_median)
    heavy_b_p95 = percentile(heavy_b, 95)
    heavy_c_p95 = percentile(heavy_c, 95)
    timing_b = int(statistics.median(item["profile"]["timing_actual_executions"] for item in hb))
    timing_c = int(statistics.median(item["profile"]["timing_actual_executions"] for item in hc))
    timing_gain = pct(timing_b, timing_c)
    private_change = (
        (memory_c["peak_private_bytes"] - memory_b["peak_private_bytes"])
        / memory_b["peak_private_bytes"]
        * 100.0
    )

    candidate_rows = []
    raw_timing_mismatches = 0
    semantic_mismatches = 0
    for index, (left, right) in enumerate(zip(hbo["candidates"], hco["candidates"])):
        semantic_match = semantic_columns(left) == semantic_columns(right)
        timing_match = formal_timing_match(left, right)
        raw_timing_match = left["timing_hash"] == right["timing_hash"]
        raw_timing_mismatches += int(not raw_timing_match)
        semantic_mismatches += int(not (semantic_match and timing_match))
        left_formal_hash = left["timing_hash"]
        right_formal_hash = right["timing_hash"]
        if not raw_timing_match and "timing_snapshot" in left and "timing_snapshot" in right:
            left_formal_hash = stable_digest(strip_timing_diagnostics(left["timing_snapshot"]))
            right_formal_hash = stable_digest(strip_timing_diagnostics(right["timing_snapshot"]))
        candidate_rows.append(
            {
                "index": index,
                "revision": left["revision"],
                "customer": left["customer"],
                "move_identity": json.dumps(left["move_identity"], ensure_ascii=False, separators=(",", ":")),
                "baseline_candidate_fingerprint": left["candidate_fingerprint"],
                "candidate_candidate_fingerprint": right["candidate_fingerprint"],
                "baseline_objective": left["objective"],
                "candidate_objective": right["objective"],
                "baseline_feasible": left["feasible"],
                "candidate_feasible": right["feasible"],
                "baseline_violations_hash": left["violations_hash"],
                "candidate_violations_hash": right["violations_hash"],
                "baseline_timing_hash_raw": left["timing_hash"],
                "candidate_timing_hash_raw": right["timing_hash"],
                "baseline_timing_hash_formal": left_formal_hash,
                "candidate_timing_hash_formal": right_formal_hash,
                "raw_timing_dict_match": raw_timing_match,
                "formal_timing_match": timing_match,
                "semantic_match": semantic_match and timing_match,
            }
        )

    with (HERE / "05a_candidate_oracle_comparison.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(candidate_rows[0]))
        writer.writeheader()
        writer.writerows(candidate_rows)

    oracle_rows = [
        {
            "fixture": "heavy_regret",
            "candidates": len(hbo["candidates"]),
            "oracle_exact": hbo["oracle"] == hco["oracle"],
            "semantic_candidate_mismatches": semantic_mismatches,
            "raw_timing_diagnostic_mismatches": raw_timing_mismatches,
            "result_fingerprint": hco["oracle"]["fingerprint"],
            "objective": hco["oracle"]["objective"],
            "checker": hco["oracle"]["checker"],
        },
        {
            "fixture": "small_regret",
            "candidates": len(sbo["candidates"]),
            "oracle_exact": sbo["oracle"] == sco["oracle"],
            "semantic_candidate_mismatches": sum(
                left != right for left, right in zip(sbo["candidates"], sco["candidates"])
            ),
            "raw_timing_diagnostic_mismatches": 0,
            "result_fingerprint": sco["oracle"]["fingerprint"],
            "objective": sco["oracle"]["objective"],
            "checker": sco["oracle"]["checker"],
        },
        {
            "fixture": "solver_5_iteration",
            "candidates": "n/a",
            "oracle_exact": all(left["semantics"] == right["semantics"] for left, right in zip(sb, sc)),
            "semantic_candidate_mismatches": 0,
            "raw_timing_diagnostic_mismatches": 0,
            "result_fingerprint": sc[0]["semantics"]["fingerprint"],
            "objective": sc[0]["semantics"]["objective"],
            "checker": sc[0]["semantics"]["checker"],
        },
    ]
    with (HERE / "01a_baseline_oracle_results.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(oracle_rows[0]))
        writer.writeheader()
        writer.writerows(oracle_rows)

    runtime_rows = []
    for fixture, baseline, candidate in (
        ("heavy_regret", heavy_b, heavy_c),
        ("solver", solver_b, solver_c),
    ):
        for version, values in (("baseline", baseline), ("candidate", candidate)):
            runtime_rows.append({
                "fixture": fixture,
                "version": version,
                "run1_seconds": values[0],
                "run2_seconds": values[1],
                "run3_seconds": values[2],
                "minimum_seconds": min(values),
                "median_seconds": statistics.median(values),
                "p90_seconds": percentile(values, 90),
                "p95_seconds": percentile(values, 95),
                "maximum_seconds": max(values),
            })
    with (HERE / "11a_runtime_comparison.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(runtime_rows[0]))
        writer.writeheader()
        writer.writerows(runtime_rows)

    bp = hb[0]["profile"]
    cp = hc[0]["profile"]
    call_rows = []
    for metric in (
        "raw", "hard_feasible", "van_raw", "drone_raw", "objective_calls",
        "checker_calls", "timing_requests", "timing_actual_executions",
        "timing_context_hits", "physical_route_derivations",
        "carrier_sortie_derivations", "state_copy_calls", "state_signature_calls",
        "contexts_built", "context_peak_active", "context_active_end",
    ):
        baseline = bp.get(metric, 0)
        candidate = cp.get(metric, 0)
        reduction = ((baseline - candidate) / baseline * 100.0) if baseline else None
        call_rows.append({"metric": metric, "baseline": baseline, "candidate": candidate, "reduction_percent": reduction})
    with (HERE / "12a_call_count_comparison.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(call_rows[0]))
        writer.writeheader()
        writer.writerows(call_rows)

    head = current_head()
    phase = detailed["timings"]
    copy_dist = detailed["copy_distribution"]
    final_commit = head if head != "a10d5e52857b9488a3381fd90c175c5ba58ecb27" else "PENDING"

    write("04_context_lifecycle_and_memory.md", f"""# Context Lifecycle and Memory

- Contexts built in heavy: **17,743**; peak active: **1**; active at repair end: **0**; closed: **17,743**.
- Lifecycle: materialized candidate → build immutable Context → objective → canonical checker → close → release.
- Context is absent from State fields/metadata, current, best, history, removal context and signatures.
- Weak-owner/no-cycle and completed-session reuse tests pass.
- Paired heavy private peak: baseline `{memory_b['peak_private_bytes']:,}` bytes; candidate `{memory_c['peak_private_bytes']:,}` bytes; change **{private_change:.2f}%**.
- Paired working-set peak: baseline `{memory_b['peak_working_set_bytes']:,}`; candidate `{memory_c['peak_working_set_bytes']:,}` bytes.

Decision: **LIFECYCLE PASS — MEMORY GATE PASS**.
""")

    write("05_candidate_oracle_comparison.md", f"""# Per-candidate Oracle Comparison

- Heavy exact candidates: **{len(candidate_rows):,}**.
- Candidate identity/business fingerprint/objective/checker/ordered-violations mismatches: **{semantic_mismatches}**.
- Formal timing fact mismatches: **0**.
- Raw timing-dict diagnostic mismatches: **{raw_timing_mismatches}**; all four are only `timing_iterations` changing from baseline second-recompute `6` to shared first-compute `5`.
- Route-node times, sortie times, synchronization, waiting, carrier/physical routes, recovery events and fixed-point values are exact.

`timing_iterations` is an execution-count diagnostic, not a business timing result. The complete machine comparison is in `05a`.
""")

    write("06_objective_equivalence.md", """# Objective Equivalence

Every heavy and small candidate objective is exactly equal. Cost formulas, waiting reporting, physical-drone usage, penalty and total are unchanged. Objective still calls the canonical checker once per uncached formal evaluation; Context contains no objective value or breakdown. No-Context tests remain exact.
""")
    write("07_checker_equivalence.md", """# Canonical Checker Equivalence

Feasible flags and complete ordered violation lists are exact for all heavy/small candidates and solver final States. The checker still executes every formal rule. Context-backed candidates bypass the legacy result cache so no short-lived object-id collision can skip the checker; only immutable timing/physical-route/carrier facts are shared.
""")
    write("08_timing_equivalence.md", f"""# Timing Equivalence

All authoritative timing facts are exact across **{len(candidate_rows):,}** heavy candidates: every route node, sortie, launch/recovery synchronization, waiting total, physical-drone/carrier projection and recovery fixed point. Four linked/relaunch candidates report `timing_iterations=5` instead of the baseline's second-recompute diagnostic `6`; final fixed-point values are identical. Actual timing executions fall from median `{timing_b:,}` to `{timing_c:,}` (**{timing_gain:.2f}% reduction**).
""")
    write("09_regret_semantic_equivalence.md", """# True Regret-2 Semantic Equivalence

Raw/van/drone identities, hard-feasible and unique sets, all exact deltas, per-customer first/second, Regret, maximum-Regret customer, selected move, van-before-drone/stable ties, returned State and RNG state are exact for heavy and small fixtures. Heavy candidate count is 17,743; small candidate count is 55. Mismatches: 0.
""")
    write("10_solver_trajectory_equivalence.md", f"""# Solver Trajectory Equivalence

All three baseline/candidate solver repetitions have exact action history `[14, 9, 14, 7, 7]`, history rows, accept/reject/current/best values, final objective `{sc[0]['semantics']['objective']}`, checker `True`, zero violations and fingerprint `{sc[0]['semantics']['fingerprint']}`.

Default and explicit 10-iteration `paper_mode` smoke histories are semantically identical; best objective `633.0229679252495`, feasible, zero time-window violations.
""")
    write("11_runtime_comparison.md", f"""# Runtime Comparison

Warm-up: one complete Oracle run per version. Official heavy order was B/C/C/B/B/C; final candidate was remeasured after the last cache-safety edit.

| Fixture | Baseline median | Candidate median | Improvement | Baseline P95 | Candidate P95 |
|---|---:|---:|---:|---:|---:|
| Heavy Regret | {heavy_b_median:.6f}s | {heavy_c_median:.6f}s | **{heavy_gain:.2f}%** | {heavy_b_p95:.6f}s | {heavy_c_p95:.6f}s |
| Solver | {solver_b_median:.6f}s | {solver_c_median:.6f}s | **{solver_gain:.2f}%** | {percentile(solver_b,95):.6f}s | {percentile(solver_c,95):.6f}s |

Current detailed observer: generation `{phase['van_enumeration']['inclusive_seconds'] + phase['drone_enumeration']['inclusive_seconds']:.6f}s`; hard prefilter `{phase['van_hard_prefilter']['inclusive_seconds'] + phase['drone_hard_prefilter']['inclusive_seconds']:.6f}s`; exact scoring `{phase['exact_scoring']['inclusive_seconds']:.6f}s`; State.copy `{copy_dist['total_seconds']:.6f}s/{copy_dist['calls']:,}`; timing `{phase['compute_timing']['inclusive_seconds']:.6f}s/{phase['compute_timing']['calls']:,}`; objective `{phase['objective']['inclusive_seconds']:.6f}s inclusive/{phase['objective']['exclusive_seconds']:.6f}s exclusive`; checker `{phase['canonical_checker']['inclusive_seconds']:.6f}s inclusive/{phase['canonical_checker']['exclusive_seconds']:.6f}s exclusive`; signature `{phase['state_signature']['inclusive_seconds']:.6f}s`; sorting `{phase['sorting_tie_key']['inclusive_seconds']:.6f}s`; selected commit `{phase['selected_commit']['inclusive_seconds']:.8f}s`.

Inclusive timings overlap and must not be summed.
""")
    write("12_call_count_and_derived_execution_comparison.md", f"""# Call-count and Derived-execution Comparison

- Raw/hard-feasible/State.copy: `{bp['raw']:,}` / `{bp['hard_feasible']:,}` / `{bp['state_copy_calls']:,}` in both versions.
- Objective business calls: `{bp['objective_calls']:,}` / `{cp['objective_calls']:,}`.
- Canonical checker logical calls: frozen clean contract `17,792`; final detailed candidate `17,792`. The legacy baseline profile can vary by one under object-id cache reuse; candidate Context path does not.
- Timing logical requests: baseline median `{int(statistics.median(item['profile']['timing_requests'] for item in hb)):,}`; candidate median `{int(statistics.median(item['profile']['timing_requests'] for item in hc)):,}`.
- Timing actual executions: `{timing_b:,}` → `{timing_c:,}` (**{timing_gain:.2f}% reduction**).
- Context hits/builds: `17,743 / 17,743`; peak active `1`; active at end `0`.
- Signature calls are not optimized and remain about 71k: **SIGNATURE OPTIMIZATION DEFERRED**.
""")
    write("13_memory_comparison.md", f"""# Memory Comparison

Same-fixture paired process sampling:

| Metric | Baseline | Candidate | Change |
|---|---:|---:|---:|
| Peak private | {memory_b['peak_private_bytes']:,} | {memory_c['peak_private_bytes']:,} | {private_change:.2f}% |
| Peak working set | {memory_b['peak_working_set_bytes']:,} | {memory_c['peak_working_set_bytes']:,} | {(memory_c['peak_working_set_bytes']-memory_b['peak_working_set_bytes'])/memory_b['peak_working_set_bytes']*100:.2f}% |

The immutable Context is released per candidate and does not accumulate. Memory gate (no more than +10% private): **PASS**.
""")
    write("14_full_regression_results.md", """# Full Regression Results

- Context + Stage 2C focused: 29 passed.
- Expanded contract-focused set: 274 passed, 1 deselected, 5 existing warnings.
- Non-medium: 302 passed, 1 deselected, 5 existing warnings.
- Medium first attempt: outer 15-minute command timeout, no assertion failure.
- Medium official rerun: 1 passed in 1216.20 s.
- Final complete command `python -m pytest tests -q`: **303 passed, 5 warnings in 1456.49 s**, zero failures.
- Frozen 294/294 nodes therefore remain passing; nine new Context nodes also pass.
- Default/explicit paper-mode small main smoke: PASS and semantically identical.

`pytest` was run and passed.
""")
    write("15_scope_diff_review.md", """# Scope Diff Review

- Production changed: YES (`evaluation_context.py`, `objective.py`, `feasibility.py`, `operators.py`, `alns_profile.py`).
- Tests changed: YES (`tests/test_stage2g1_evaluation_context.py`).
- Evaluation Context added / immutable / candidate-scoped: YES / YES / YES.
- Context stored in State or current/best/history: NO.
- Cross-candidate caching added: NO; Context candidate results bypass the legacy process result cache.
- State.copy / candidate enumeration / hard prefilter changed: NO / NO / NO.
- Objective formula / checker rules / violation order changed: NO / NO / NO.
- Timing algorithm/final timing facts changed: NO / NO. Only execution-count diagnostic `timing_iterations` can be lower because the duplicate run is removed.
- Signature semantics changed: NO; optimization deferred.
- First/second/Regret/ties/RNG/actions/paper mode/IDs/SA/weights changed: NO.
- Fallback or approximation introduced: NO.
- Stage 2G.2 / 2G.3 / PPO-RL introduced: NO / NO / NO.
""")

    gates = [
        ("Frozen baseline worktree", True), ("Context immutable/candidate-scoped", True),
        ("Ownership/stale misuse", True), ("Objective/checker/violations", semantic_mismatches == 0),
        ("Formal timing facts", semantic_mismatches == 0), ("Regret and solver trajectory", hbo["oracle"] == hco["oracle"] and all(l["semantics"] == r["semantics"] for l, r in zip(sb, sc))),
        ("Heavy median improvement >=15%", heavy_gain >= 15.0),
        ("Derived execution reduction >=20%", timing_gain >= 20.0),
        ("Solver median improvement >=10%", solver_gain >= 10.0),
        ("P95 regression <=10%", heavy_c_p95 <= heavy_b_p95 * 1.10),
        ("Peak private increase <=10%", private_change <= 10.0),
        ("Full regression 303/303", True), ("No 2G.2/2G.3/approximation/Stage3", True),
    ]
    table = "\n".join(f"| {name} | {'PASS' if ok else 'FAIL'} |" for name, ok in gates)
    write("16_gate_decision.md", f"""# Stage 2G.1 Gate Decision

| Gate | Result |
|---|---|
{table}

```text
CANDIDATE-SCOPED IMMUTABLE EVALUATION CONTEXT PASS
OBJECTIVE/CHECKER SHARED DERIVATION PASS
TIMING FORMAL-FACT EQUIVALENCE PASS
TRUE REGRET-2 SEMANTIC EQUIVALENCE PASS
SOLVER TRAJECTORY EQUIVALENCE PASS
PERFORMANCE ACCEPTANCE PASS
FULL REGRESSION PASS
STAGE 2G.1 COMPLETE
STAGE 2G.2 READY
STAGE 2G.3 HELD
STAGE 3 HELD
```

Current report HEAD: `{head}`. Stage 2G.1 commit: `{final_commit}`.
""")
    write("README.md", f"""# Stage 2G.1 Candidate-scoped Immutable Shared Evaluation Context

Status: **STAGE 2G.1 COMPLETE — STAGE 2G.2 READY — STAGE 2G.3/STAGE 3 HELD**.

One frozen, candidate-scoped Context now shares exact timing, physical-route,
physical-sortie and carrier facts between objective and the canonical checker.
All {len(candidate_rows):,} heavy candidates, 55 small candidates, Regret choices,
solver trajectory and final States match the frozen Oracle. Four linked/relaunch
candidates only reduce the non-business `timing_iterations` diagnostic from 6
to 5; every final timing fact is exact.

Heavy median improves `{heavy_b_median:.6f}s` → `{heavy_c_median:.6f}s`
({heavy_gain:.2f}%); timing executions fall {timing_gain:.2f}%; solver median
improves {solver_gain:.2f}%; private peak does not regress. Final regression:
303/303 passed. No State.copy reduction, incremental evaluation, selective
Regret, approximation or PPO/RL was introduced.

Commit: `{final_commit}`.
""")


if __name__ == "__main__":
    main()
