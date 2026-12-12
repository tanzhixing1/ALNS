from __future__ import annotations

import functools
import hashlib
import json
import runpy
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np


def safe(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, dict):
        return {str(key): safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [safe(item) for item in value]
    return repr(value)


def digest(value: Any) -> str:
    payload = json.dumps(
        safe(value), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def main() -> None:
    if len(sys.argv) < 4 or sys.argv[1] != "--metrics-output":
        raise SystemExit(
            "usage: main_runtime_observer.py --metrics-output FILE MAIN.py [main args]"
        )

    metrics_output = Path(sys.argv[2]).resolve()
    main_path = Path(sys.argv[3]).resolve()
    main_args = sys.argv[4:]
    package_root = main_path.parent
    sys.path.insert(0, str(package_root))

    import alns_profile
    import alns_solver
    import operators

    original_run = alns_solver.run_c_alns
    original_repairs = dict(operators.REPAIR_OPERATORS)
    repair_calls: list[dict[str, Any]] = []
    captured: dict[str, Any] = {}

    def repair_candidate_count(name: str) -> int:
        profile = getattr(alns_profile, "_PROFILE", {})
        repair = profile.get("repair", {}).get(name, {})
        return int(repair.get("candidate_count", 0))

    for repair_name, original in original_repairs.items():
        def make_timed(name: str, function):
            @functools.wraps(function)
            def timed(state, rng, data, config, *args, **kwargs):
                before_candidates = repair_candidate_count(name)
                started = time.perf_counter()
                try:
                    return function(state, rng, data, config, *args, **kwargs)
                finally:
                    repair_calls.append(
                        {
                            "repair": name,
                            "repair_seconds": time.perf_counter() - started,
                            "unassigned_before": len(state.unassigned),
                            "candidate_count": (
                                repair_candidate_count(name) - before_candidates
                            ),
                        }
                    )
            return timed

        operators.REPAIR_OPERATORS[repair_name] = make_timed(repair_name, original)

    @functools.wraps(original_run)
    def capture_run(data, config):
        result = original_run(data, config)
        captured["result"] = result
        captured["config"] = config
        return result

    alns_solver.run_c_alns = capture_run
    sys.argv = [str(main_path), *main_args]
    main_started = time.perf_counter()
    try:
        runpy.run_path(str(main_path), run_name="__main__")
    finally:
        main_wall_seconds = time.perf_counter() - main_started
        alns_solver.run_c_alns = original_run
        operators.REPAIR_OPERATORS.clear()
        operators.REPAIR_OPERATORS.update(original_repairs)

    result = captured.get("result")
    if result is None:
        raise RuntimeError("main.py did not return an ALNS result")
    config = captured["config"]
    if len(repair_calls) != len(result.history):
        raise RuntimeError(
            f"observer repair/history mismatch: {len(repair_calls)} != {len(result.history)}"
        )

    for call, row in zip(repair_calls, result.history):
        call.update(
            {
                "iteration": int(row["iteration"]),
                "action_id": int(row["action_id"]),
                "destroy": str(row["destroy"]),
                "operator_mode": str(row["operator_mode"]),
            }
        )

    history_keys = (
        "iteration",
        "action_id",
        "action_display_name",
        "destroy",
        "repair",
        "accepted",
        "candidate_feasible",
        "current_cost",
        "candidate_cost",
        "best_cost",
        "operator_mode",
        "action_registry_fingerprint",
        "no_improve_counter",
        "violations",
    )
    metadata = result.best_state.metadata
    payload = {
        "observer_contract": {
            "production_changed": False,
            "rng_calls_added": 0,
            "objective_calls_added": 0,
            "checker_calls_added": 0,
            "action_history_changed": False,
            "timing_clock": "time.perf_counter",
        },
        "config": {
            "num_orders": int(config.data.num_orders),
            "num_customers": int(config.data.num_customers),
            "num_containers": int(config.data.num_containers),
            "num_transshipments": int(config.data.num_transshipments),
            "requested_iterations": int(config.alns.max_iterations),
            "max_no_improve": int(config.alns.max_no_improve),
            "early_stop_enabled": bool(config.alns.early_stop_enabled),
            "seed": int(config.alns.random_seed),
            "operator_mode": result.operator_mode.value,
        },
        "main_wall_seconds_observer": main_wall_seconds,
        "solver_runtime_seconds": float(result.runtime_seconds),
        "actual_iterations": int(result.actual_iterations),
        "no_improve_counter": int(result.no_improve_counter),
        "early_stop_triggered": bool(result.early_stop_triggered),
        "phase_timings": safe(result.phase_timings),
        "action_registry_fingerprint": result.action_registry_fingerprint,
        "history": [
            {key: safe(row.get(key)) for key in history_keys}
            for row in result.history
        ],
        "repair_calls": repair_calls,
        "profile": safe(result.profile),
        "final_state_fingerprint": digest(result.best_state.cache_signature()),
        "final_feasible": bool(metadata.get("feasible", False)),
        "final_violations": safe(metadata.get("feasibility_violations", [])),
        "final_unassigned": safe(result.best_state.unassigned),
        "best_objective": float(result.history[-1]["best_cost"]),
    }
    metrics_output.parent.mkdir(parents=True, exist_ok=True)
    metrics_output.write_text(
        json.dumps(safe(payload), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "observer_metrics": str(metrics_output),
                "actual_iterations": result.actual_iterations,
                "early_stop_triggered": result.early_stop_triggered,
            }
        )
    )


if __name__ == "__main__":
    main()
