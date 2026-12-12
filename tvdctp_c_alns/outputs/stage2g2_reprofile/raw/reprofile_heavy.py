from __future__ import annotations

import argparse
import cProfile
import ctypes
import hashlib
import json
import pstats
import sys
import time
from collections import defaultdict
from ctypes import wintypes
from pathlib import Path
from typing import Any, Callable

import numpy as np


PACKAGE_ROOT = Path(__file__).resolve().parents[3]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

import alns_profile
import evaluation_context
import feasibility
import objective as objective_module
import operators
from alns_solver import run_c_alns
from config import build_config
from dataset_loader import generate_toy_data
from state import TVDState


HEAVY_FINGERPRINT = "322c9cbceb26cde7319950e575dd3e8a26574643d143036715bedd9f88ad1a17"


class CapturedHeavyFixture(Exception):
    def __init__(self, state: TVDState, data: Any, config: Any):
        super().__init__("captured heavy fixture")
        self.state = state
        self.data = data
        self.config = config


def heavy_fixture() -> tuple[TVDState, Any, Any]:
    config = build_config(
        num_customers=20,
        num_orders=20,
        num_transshipments=2,
        num_containers=2,
        iterations=10,
        seed=42,
    )
    data = generate_toy_data(config)
    original = operators.REPAIR_OPERATORS["regret_repair"]
    calls = 0

    def capture_second(state, rng, current_data, current_config):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise CapturedHeavyFixture(state.copy(), current_data, current_config)
        return original(state, rng, current_data, current_config)

    operators.REPAIR_OPERATORS["regret_repair"] = capture_second
    try:
        run_c_alns(data, config)
    except CapturedHeavyFixture as captured:
        state = captured.state
        fingerprint = operators._state_business_fingerprint(state)
        if fingerprint != HEAVY_FINGERPRINT:
            raise AssertionError(
                f"heavy fixture fingerprint mismatch: {fingerprint}"
            )
        return state, captured.data, captured.config
    finally:
        operators.REPAIR_OPERATORS["regret_repair"] = original
    raise AssertionError("heavy fixture was not reached")


def process_memory() -> dict[str, int]:
    class ProcessMemoryCountersEx(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
            ("PrivateUsage", ctypes.c_size_t),
        ]

    counters = ProcessMemoryCountersEx()
    counters.cb = ctypes.sizeof(counters)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(ProcessMemoryCountersEx),
        wintypes.DWORD,
    ]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    if not psapi.GetProcessMemoryInfo(
        kernel32.GetCurrentProcess(),
        ctypes.byref(counters),
        counters.cb,
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    return {
        "peak_working_set_bytes": int(counters.PeakWorkingSetSize),
        "peak_private_bytes": int(counters.PeakPagefileUsage),
        "private_bytes": int(counters.PrivateUsage),
    }


def digest(value: Any) -> str:
    return hashlib.sha256(repr(value).encode("utf-8")).hexdigest()


def trace_summary(traces: list[dict[str, Any]]) -> dict[str, Any]:
    selected = [
        row
        for row in traces
        if row["selected"] and row["selected_customer"] is not None
    ]
    return {
        "raw_feasible_candidates": sum(
            int(row["raw_candidate_count"]) for row in traces
        ),
        "exact_evaluated_candidates": sum(
            int(row["unique_candidate_count"]) for row in traces
        ),
        "van_feasible_candidates": sum(
            int(row["van_candidate_count"]) for row in traces
        ),
        "drone_feasible_candidates": sum(
            int(row["drone_candidate_count"]) for row in traces
        ),
        "ranking_seconds": sum(float(row["ranking_seconds"]) for row in traces),
        "enumeration_and_scoring_seconds": sum(
            float(row["enumeration_seconds"]) for row in traces
        ),
        "selected_customers": [int(row["selected_customer"]) for row in selected],
        "selected_moves": [row["best_move_identity"] for row in selected],
        "selected_move_digest": digest(
            [
                (
                    int(row["selected_customer"]),
                    row["best_move_identity"],
                    row["best_delta"],
                    row["second_move_identity"],
                    row["second_delta"],
                    row["regret"],
                )
                for row in selected
            ]
        ),
    }


def profile_summary(profile: dict[str, Any]) -> dict[str, Any]:
    repair = profile.get("repair", {}).get("regret_repair", {})
    return {
        "state_copy_calls": int(profile.get("state_copy_calls", 0)),
        "state_deepcopy_calls": int(profile.get("state_deepcopy_calls", 0)),
        "selective_materialization_calls": int(
            profile.get("state_regret_selective_copy_calls", 0)
        ),
        "selective_deepcopy_calls": int(
            profile.get("state_regret_selective_deepcopy_calls", 0)
        ),
        "state_signature_calls": int(profile.get("state_signature_calls", 0)),
        "state_signature_time_total": float(
            profile.get("state_signature_time_total", 0.0)
        ),
        "timing_requests": int(profile.get("compute_timing_requests", 0)),
        "timing_actual_executions": int(
            profile.get("compute_timing_actual_executions", 0)
        ),
        "timing_context_hits": int(profile.get("compute_timing_context_hits", 0)),
        "physical_route_derivations": int(
            profile.get("physical_route_derivation_executions", 0)
        ),
        "carrier_sortie_derivations": int(
            profile.get("carrier_sortie_derivation_executions", 0)
        ),
        "objective_calls": int(profile.get("objective_calls", 0)),
        "checker_calls": int(profile.get("check_solution_feasible_calls", 0)),
        "van_raw_attempts": int(profile.get("van_insert_candidates", 0)),
        "drone_raw_attempts": int(profile.get("drone_insert_candidates", 0)),
        "repair_candidate_checks": int(repair.get("candidate_count", 0)),
        "repair_feasible_candidates": int(
            repair.get("feasible_candidate_count", 0)
        ),
        "repair_van_checks": int(repair.get("van_candidate_count", 0)),
        "repair_drone_checks": int(repair.get("drone_candidate_count", 0)),
        "repair_rejections": profile.get("repair_rejections", {}),
    }


def execute_heavy(
    *,
    install_instrumentation: Callable[[], tuple[dict[str, Any], Callable[[], None]]]
    | None = None,
    profiler: cProfile.Profile | None = None,
) -> dict[str, Any]:
    state, data, config = heavy_fixture()
    alns_profile.reset_profile()
    timers: dict[str, Any] = {}
    restore = lambda: None
    if install_instrumentation is not None:
        timers, restore = install_instrumentation()
    traces: list[dict[str, Any]] = []
    rng = np.random.default_rng(2026)
    rng_before = digest(rng.bit_generator.state)
    started = time.perf_counter()
    try:
        if profiler is None:
            repaired = operators.regret_repair(
                state,
                rng,
                data,
                config,
                trace_collector=traces.append,
            )
        else:
            repaired = profiler.runcall(
                operators.regret_repair,
                state,
                rng,
                data,
                config,
                traces.append,
            )
    finally:
        elapsed = time.perf_counter() - started
        restore()

    total, _ = objective_module.objective(repaired, data, config)
    feasible, violations = feasibility.check_solution_feasible(
        repaired, data, config
    )
    profile = alns_profile.snapshot_profile()
    trace = trace_summary(traces)
    prof = profile_summary(profile)
    raw_attempts = prof["van_raw_attempts"] + prof["drone_raw_attempts"]
    return {
        "wall_seconds": elapsed,
        **process_memory(),
        "raw_candidate_attempts": raw_attempts,
        "hard_prefilter_rejected": (
            raw_attempts - trace["exact_evaluated_candidates"]
        ),
        "trace": trace,
        "profile": prof,
        "timers": timers,
        "objective": total,
        "checker": feasible,
        "violations": violations,
        "returned_fingerprint": operators._state_business_fingerprint(repaired),
        "rng_before_digest": rng_before,
        "rng_after_digest": digest(rng.bit_generator.state),
    }


class TimerRegistry:
    def __init__(self) -> None:
        self.values: dict[str, dict[str, float | int]] = defaultdict(
            lambda: {
                "calls": 0,
                "inclusive_seconds": 0.0,
                "exclusive_seconds": 0.0,
            }
        )
        self.stack: list[dict[str, float]] = []
        self.score_depth = 0
        self.trace_depth = 0

    def record_call(
        self, name: str, function: Callable[..., Any], *args: Any, **kwargs: Any
    ) -> Any:
        frame = {"child_seconds": 0.0}
        self.stack.append(frame)
        started = time.perf_counter()
        try:
            return function(*args, **kwargs)
        finally:
            elapsed = time.perf_counter() - started
            self.stack.pop()
            stats = self.values[name]
            stats["calls"] = int(stats["calls"]) + 1
            stats["inclusive_seconds"] = float(stats["inclusive_seconds"]) + elapsed
            stats["exclusive_seconds"] = float(stats["exclusive_seconds"]) + max(
                0.0, elapsed - frame["child_seconds"]
            )
            if self.stack:
                self.stack[-1]["child_seconds"] += elapsed

    def wrapper(self, name: str, function: Callable[..., Any]) -> Callable[..., Any]:
        def measured(*args: Any, **kwargs: Any) -> Any:
            return self.record_call(name, function, *args, **kwargs)

        measured.__name__ = getattr(function, "__name__", name)
        measured.__doc__ = getattr(function, "__doc__", None)
        return measured

    def snapshot(self) -> dict[str, Any]:
        return {key: dict(value) for key, value in sorted(self.values.items())}


def install_timers() -> tuple[dict[str, Any], Callable[[], None]]:
    registry = TimerRegistry()
    restorers: list[Callable[[], None]] = []

    def patch(owner: Any, attribute: str, name: str) -> Callable[..., Any]:
        original = getattr(owner, attribute)
        wrapped = registry.wrapper(name, original)
        setattr(owner, attribute, wrapped)
        restorers.append(lambda: setattr(owner, attribute, original))
        return wrapped

    patch(operators, "_enumerate_feasible_van_moves", "candidate_generation_van")
    patch(operators, "_enumerate_feasible_drone_moves", "candidate_generation_drone")
    patch(operators, "_van_insert_hard_feasible", "hard_prefilter_van")
    patch(operators, "_drone_insert_hard_feasible", "hard_prefilter_drone")
    patch(
        operators,
        "_drone_local_feasibility_cache_key",
        "candidate_identity_drone_key",
    )
    patch(operators, "_regret_move_identity", "candidate_identity_regret_move")
    patch(operators, "_deduplicate_regret_moves", "candidate_dedup")
    patch(
        operators,
        "_drone_physical_local_check",
        "local_physical_carrier_check",
    )

    original_score = operators._score_regret_moves_with_exact_objective_delta

    def score_wrapper(*args: Any, **kwargs: Any) -> Any:
        registry.score_depth += 1
        try:
            return registry.record_call(
                "exact_candidate_scoring", original_score, *args, **kwargs
            )
        finally:
            registry.score_depth -= 1

    operators._score_regret_moves_with_exact_objective_delta = score_wrapper
    restorers.append(
        lambda: setattr(
            operators,
            "_score_regret_moves_with_exact_objective_delta",
            original_score,
        )
    )

    original_apply = operators._apply_move

    def apply_wrapper(*args: Any, **kwargs: Any) -> Any:
        category = (
            "candidate_apply_move"
            if registry.score_depth
            else "selected_move_commit"
        )
        return registry.record_call(category, original_apply, *args, **kwargs)

    operators._apply_move = apply_wrapper
    restorers.append(lambda: setattr(operators, "_apply_move", original_apply))

    original_trace = operators._regret_trace_event

    def trace_wrapper(*args: Any, **kwargs: Any) -> Any:
        registry.trace_depth += 1
        try:
            return original_trace(*args, **kwargs)
        finally:
            registry.trace_depth -= 1

    operators._regret_trace_event = trace_wrapper
    restorers.append(
        lambda: setattr(operators, "_regret_trace_event", original_trace)
    )

    original_priority = operators._regret_customer_priority_key

    def priority_wrapper(*args: Any, **kwargs: Any) -> Any:
        category = (
            "trace_priority_render"
            if registry.trace_depth
            else "customer_selection_priority"
        )
        return registry.record_call(category, original_priority, *args, **kwargs)

    operators._regret_customer_priority_key = priority_wrapper
    restorers.append(
        lambda: setattr(
            operators, "_regret_customer_priority_key", original_priority
        )
    )

    original_full_copy = TVDState.copy
    full_copy_wrapper = registry.wrapper("full_state_copy", original_full_copy)
    TVDState.copy = full_copy_wrapper
    restorers.append(lambda: setattr(TVDState, "copy", original_full_copy))

    original_selective = TVDState.copy_for_regret_candidate
    selective_wrapper = registry.wrapper(
        "selective_materialization", original_selective
    )
    TVDState.copy_for_regret_candidate = selective_wrapper
    restorers.append(
        lambda: setattr(
            TVDState, "copy_for_regret_candidate", original_selective
        )
    )

    original_signature = TVDState.cache_signature
    signature_wrapper = registry.wrapper("state_signature", original_signature)
    TVDState.cache_signature = signature_wrapper
    restorers.append(
        lambda: setattr(TVDState, "cache_signature", original_signature)
    )

    original_timing = feasibility.compute_timing
    timing_wrapper = registry.wrapper("compute_timing", original_timing)
    feasibility.compute_timing = timing_wrapper
    restorers.append(
        lambda: setattr(feasibility, "compute_timing", original_timing)
    )

    original_checker = feasibility.check_solution_feasible
    checker_wrapper = registry.wrapper("checker", original_checker)
    feasibility.check_solution_feasible = checker_wrapper
    objective_module.check_solution_feasible = checker_wrapper
    operators.check_solution_feasible = checker_wrapper
    restorers.extend(
        [
            lambda: setattr(
                feasibility, "check_solution_feasible", original_checker
            ),
            lambda: setattr(
                objective_module, "check_solution_feasible", original_checker
            ),
            lambda: setattr(
                operators, "check_solution_feasible", original_checker
            ),
        ]
    )

    original_objective = objective_module.objective
    objective_wrapper = registry.wrapper("objective", original_objective)
    objective_module.objective = objective_wrapper
    operators.objective = objective_wrapper
    restorers.extend(
        [
            lambda: setattr(objective_module, "objective", original_objective),
            lambda: setattr(operators, "objective", original_objective),
        ]
    )

    original_usage = objective_module._vehicle_usage_counts
    usage_wrapper = registry.wrapper("structural_vehicle_usage", original_usage)
    objective_module._vehicle_usage_counts = usage_wrapper
    restorers.append(
        lambda: setattr(
            objective_module, "_vehicle_usage_counts", original_usage
        )
    )

    timers: dict[str, Any] = {}

    def restore() -> None:
        timers.update(registry.snapshot())
        for action in reversed(restorers):
            action()

    return timers, restore


def cprofile_rows(profile: cProfile.Profile) -> list[dict[str, Any]]:
    stats = pstats.Stats(profile)
    rows = []
    for (filename, line, name), values in stats.stats.items():
        primitive, total_calls, self_time, cumulative_time, _ = values
        rows.append(
            {
                "file": Path(filename).name,
                "line": int(line),
                "name": str(name),
                "primitive_calls": int(primitive),
                "total_calls": int(total_calls),
                "self_seconds": float(self_time),
                "cumulative_seconds": float(cumulative_time),
            }
        )
    rows.sort(key=lambda row: row["cumulative_seconds"], reverse=True)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("control", "detailed", "cprofile"))
    parser.add_argument("--prof-output")
    args = parser.parse_args()

    if args.mode == "control":
        result = execute_heavy()
    elif args.mode == "detailed":
        result = execute_heavy(install_instrumentation=install_timers)
    else:
        profiler = cProfile.Profile()
        result = execute_heavy(profiler=profiler)
        if args.prof_output:
            Path(args.prof_output).parent.mkdir(parents=True, exist_ok=True)
            profiler.dump_stats(args.prof_output)
        rows = cprofile_rows(profiler)
        result["cprofile_top_cumulative"] = rows[:50]
        result["cprofile_top_self"] = sorted(
            rows, key=lambda row: row["self_seconds"], reverse=True
        )[:50]
        interesting = {
            "compute_timing",
            "_build_van_timelines",
            "_compute_sortie_events",
            "_events_close",
            "check_solution_feasible",
            "objective",
            "cache_signature",
            "copy_for_regret_candidate",
            "_drone_physical_local_check",
            "_enumerate_feasible_drone_moves",
            "_enumerate_feasible_drone_moves_for_customers",
            "_drone_insert_hard_feasible",
            "_regret_move_identity",
            "_apply_move",
        }
        result["cprofile_interesting"] = [
            row for row in rows if row["name"] in interesting
        ]

    print(
        "STAGE2G2R_JSON="
        + json.dumps(result, ensure_ascii=False, sort_keys=True),
        flush=True,
    )


if __name__ == "__main__":
    main()
