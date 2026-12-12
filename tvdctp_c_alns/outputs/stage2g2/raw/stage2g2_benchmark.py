from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import time
from ctypes import wintypes

import numpy as np

import alns_profile
import operators
from alns_solver import run_c_alns
from config import build_config
from dataset_loader import generate_toy_data
from feasibility import check_solution_feasible
from objective import objective


HEAVY_FINGERPRINT = "322c9cbceb26cde7319950e575dd3e8a26574643d143036715bedd9f88ad1a17"


class _CapturedHeavyFixture(Exception):
    def __init__(self, state, data, config):
        super().__init__("captured heavy fixture")
        self.state = state
        self.data = data
        self.config = config


def _heavy_fixture():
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
            raise _CapturedHeavyFixture(
                state.copy(), current_data, current_config
            )
        return original(state, rng, current_data, current_config)

    operators.REPAIR_OPERATORS["regret_repair"] = capture_second
    try:
        run_c_alns(data, config)
    except _CapturedHeavyFixture as captured:
        state = captured.state
        if operators._state_business_fingerprint(state) != HEAVY_FINGERPRINT:
            raise AssertionError("heavy fixture fingerprint mismatch")
        return state, captured.data, captured.config
    finally:
        operators.REPAIR_OPERATORS["regret_repair"] = original
    raise AssertionError("heavy fixture was not reached")


def _process_memory():
    class PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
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

    counters = PROCESS_MEMORY_COUNTERS_EX()
    counters.cb = ctypes.sizeof(counters)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(PROCESS_MEMORY_COUNTERS_EX),
        wintypes.DWORD,
    ]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    succeeded = psapi.GetProcessMemoryInfo(
        kernel32.GetCurrentProcess(),
        ctypes.byref(counters),
        counters.cb,
    )
    if not succeeded:
        raise ctypes.WinError(ctypes.get_last_error())
    return {
        "peak_working_set_bytes": int(counters.PeakWorkingSetSize),
        "peak_private_bytes": int(counters.PeakPagefileUsage),
        "private_bytes": int(counters.PrivateUsage),
    }


def run_heavy():
    state, data, config = _heavy_fixture()
    alns_profile.reset_profile()
    traces = []
    started = time.perf_counter()
    repaired = operators.regret_repair(
        state,
        np.random.default_rng(2026),
        data,
        config,
        trace_collector=traces.append,
    )
    elapsed = time.perf_counter() - started
    total, _ = objective(repaired, data, config)
    feasible, violations = check_solution_feasible(repaired, data, config)
    profile = alns_profile.snapshot_profile()
    return {
        "wall_seconds": elapsed,
        **_process_memory(),
        "profile": {
            key: profile.get(key)
            for key in (
                "state_copy_calls",
                "state_deepcopy_calls",
                "state_regret_selective_copy_calls",
                "state_regret_selective_deepcopy_calls",
                "objective_calls",
                "check_solution_feasible_calls",
                "compute_timing_actual_executions",
            )
        },
        "raw_candidates": sum(int(row["raw_candidate_count"]) for row in traces),
        "exact_candidates": sum(int(row["unique_candidate_count"]) for row in traces),
        "selected_customers": [
            int(row["selected_customer"])
            for row in traces
            if row["selected"] and row["selected_customer"] is not None
        ],
        "selected_moves": [
            row["best_move_identity"]
            for row in traces
            if row["selected"] and row["selected_customer"] is not None
        ],
        "objective": total,
        "fingerprint": operators._state_business_fingerprint(repaired),
        "checker": feasible,
        "violations": violations,
    }


def run_audit():
    state, data, config = _heavy_fixture()
    original = operators._score_regret_moves_with_exact_objective_delta
    counts = {
        "candidates": 0,
        "candidate_mismatches": 0,
        "objective_mismatches": 0,
        "checker_mismatches": 0,
        "timing_mismatches": 0,
    }
    baseline_digest = hashlib.sha256()
    optimized_digest = hashlib.sha256()

    def dual_score(customer, moves, current, current_data, current_config):
        old_base, _ = objective(
            current.copy(), current_data, current_config, use_result_cache=False
        )
        new_base, _ = objective(
            current.copy_for_regret_candidate(),
            current_data,
            current_config,
            use_result_cache=False,
        )
        if old_base != new_base:
            raise AssertionError("base objective mismatch")
        scored = []
        for move in moves:
            old = current.copy()
            new = current.copy_for_regret_candidate(
                mutable_van_id=move.van_id if move.mode == "van" else None
            )
            old_move = operators._copy_move(move)
            new_move = operators._copy_move(move)
            operators._apply_move(old, customer, old_move)
            operators._apply_move(new, customer, new_move)
            old_signature = old.cache_signature()
            new_signature = new.cache_signature()
            if old_signature != new_signature:
                counts["candidate_mismatches"] += 1
            old_total, old_breakdown = operators.evaluate_candidate_objective(
                old, current_data, current_config
            )
            new_total, new_breakdown = operators.evaluate_candidate_objective(
                new, current_data, current_config
            )
            if old_total != new_total or old_breakdown != new_breakdown:
                counts["objective_mismatches"] += 1
            if (
                old_breakdown.get("feasible") != new_breakdown.get("feasible")
                or old_breakdown.get("violations") != new_breakdown.get("violations")
            ):
                counts["checker_mismatches"] += 1
            if old.timing != new.timing:
                counts["timing_mismatches"] += 1
            identity = operators._regret_move_identity(customer, move, current)
            old_record = (
                int(customer),
                identity,
                old_signature,
                old_total,
                old_breakdown.get("feasible"),
                tuple(old_breakdown.get("violations", [])),
                old.timing,
            )
            new_record = (
                int(customer),
                identity,
                new_signature,
                new_total,
                new_breakdown.get("feasible"),
                tuple(new_breakdown.get("violations", [])),
                new.timing,
            )
            baseline_digest.update(repr(old_record).encode("utf-8"))
            optimized_digest.update(repr(new_record).encode("utf-8"))
            counts["candidates"] += 1
            scored.append(
                operators._copy_move(move, cost=float(new_total - new_base))
            )
        return scored

    operators._score_regret_moves_with_exact_objective_delta = dual_score
    traces = []
    try:
        repaired = operators.regret_repair(
            state,
            np.random.default_rng(2026),
            data,
            config,
            trace_collector=traces.append,
        )
    finally:
        operators._score_regret_moves_with_exact_objective_delta = original
    selected = [
        (
            row["selected_customer"],
            row["best_move_identity"],
            row["best_delta"],
            row["second_move_identity"],
            row["second_delta"],
            row["regret"],
        )
        for row in traces
        if row["selected"] and row["selected_customer"] is not None
    ]
    return {
        **counts,
        "digest_baseline": baseline_digest.hexdigest(),
        "digest_optimized": optimized_digest.hexdigest(),
        "selection_trace": selected,
        "selected_customers": [int(row[0]) for row in selected],
        "final_fingerprint": operators._state_business_fingerprint(repaired),
        "final_objective": objective(repaired, data, config)[0],
    }


def run_solver():
    config = build_config(
        num_customers=10,
        num_orders=10,
        num_transshipments=2,
        num_containers=1,
        iterations=5,
        seed=4,
    )
    data = generate_toy_data(config)
    started = time.perf_counter()
    result = run_c_alns(data, config)
    elapsed = time.perf_counter() - started
    total, _ = objective(result.best_state, data, config)
    feasible, violations = check_solution_feasible(result.best_state, data, config)
    return {
        "wall_seconds": elapsed,
        "action_history": [int(row["action_id"]) for row in result.history],
        "accept_history": [bool(row["accepted"]) for row in result.history],
        "current_history": [float(row["current_cost"]) for row in result.history],
        "best_history": [float(row["best_cost"]) for row in result.history],
        "objective": total,
        "fingerprint": operators._state_business_fingerprint(result.best_state),
        "checker": feasible,
        "violations": violations,
        "profile": result.profile,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("audit", "heavy", "solver"))
    args = parser.parse_args()
    result = {"audit": run_audit, "heavy": run_heavy, "solver": run_solver}[args.mode]()
    print("STAGE2G2_JSON=" + json.dumps(result, ensure_ascii=False, sort_keys=True))
