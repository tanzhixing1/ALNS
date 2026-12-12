from __future__ import annotations

import argparse
import copy
import csv
import functools
import hashlib
import json
import pickle
import statistics
import sys
import threading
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


def percentile(values: list[float], percent: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(float(item) for item in values)
    position = (len(ordered) - 1) * percent / 100.0
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


class MemorySampler:
    def __init__(self) -> None:
        self.peak_working_set = 0
        self.peak_private = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._sample, daemon=True)

    def _sample(self) -> None:
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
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

        get_memory = ctypes.windll.psapi.GetProcessMemoryInfo
        get_memory.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(Counters),
            wintypes.DWORD,
        ]
        get_memory.restype = wintypes.BOOL
        ctypes.windll.kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        process = ctypes.windll.kernel32.GetCurrentProcess()
        while not self._stop.wait(0.02):
            counters = Counters()
            counters.cb = ctypes.sizeof(Counters)
            if get_memory(process, ctypes.byref(counters), counters.cb):
                self.peak_working_set = max(
                    self.peak_working_set, int(counters.WorkingSetSize)
                )
                self.peak_private = max(
                    self.peak_private, int(counters.PrivateUsage)
                )

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self._stop.set()
        self._thread.join(timeout=2.0)


def load_runtime(package_root: Path) -> dict[str, Any]:
    sys.path.insert(0, str(package_root.resolve()))
    import alns_profile
    import alns_solver
    import feasibility
    import objective
    import operators
    from config import build_config
    from dataset_loader import generate_toy_data
    from initial_solution import initial_solution

    return locals()


def state_fingerprint(state: Any) -> str:
    return digest(state.cache_signature())


def rng_from_state(saved_state: dict[str, Any]) -> np.random.Generator:
    rng = np.random.default_rng()
    rng.bit_generator.state = copy.deepcopy(saved_state)
    return rng


def capture_heavy(rt: dict[str, Any], output: Path) -> dict[str, Any]:
    build_config = rt["build_config"]
    generate_toy_data = rt["generate_toy_data"]
    operators = rt["operators"]
    alns_solver = rt["alns_solver"]
    config = build_config(
        num_orders=20,
        num_customers=20,
        num_containers=2,
        num_transshipments=2,
        iterations=10,
        seed=42,
        operator_mode="paper_mode",
    )
    data = generate_toy_data(config)
    original = operators.REPAIR_OPERATORS["regret_repair"]
    captured: dict[str, Any] = {}
    calls = 0

    class Captured(RuntimeError):
        pass

    @functools.wraps(original)
    def capture(state, rng, data_arg, config_arg, *args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            captured["state"] = state.copy()
            captured["rng_state"] = copy.deepcopy(rng.bit_generator.state)
            raise Captured
        return original(state, rng, data_arg, config_arg, *args, **kwargs)

    operators.REPAIR_OPERATORS["regret_repair"] = capture
    started = time.perf_counter()
    try:
        alns_solver.run_c_alns(data, config)
    except Captured:
        pass
    finally:
        operators.REPAIR_OPERATORS["regret_repair"] = original
        setattr(config.alns, "_inside_alns_loop", False)
    if "state" not in captured:
        raise RuntimeError("deterministic second Regret fixture was not captured")
    fixture = {
        "state": captured["state"],
        "rng_state": captured["rng_state"],
        "data": data,
        "config": config,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("wb") as handle:
        pickle.dump(fixture, handle, protocol=pickle.HIGHEST_PROTOCOL)
    return {
        "capture_seconds": time.perf_counter() - started,
        "fingerprint": state_fingerprint(captured["state"]),
        "unassigned": list(captured["state"].unassigned),
        "customers": 20,
        "containers": 2,
        "transshipments": 2,
        "seed": 42,
        "operator_mode": "paper_mode",
    }


def small_fixture(rt: dict[str, Any]) -> dict[str, Any]:
    config = rt["build_config"](
        num_customers=6,
        num_orders=6,
        num_transshipments=2,
        num_containers=1,
        iterations=1,
        seed=42,
        warehouse_num_vans={3: 2, 4: 2},
        drones_per_van=2,
        operator_mode="paper_mode",
    )
    config.data.high_floor_ratio = 0.0
    data = rt["generate_toy_data"](config)
    data.is_high_floor = {customer: False for customer in data.customers}
    state = rt["initial_solution"](data, config)
    selected = state.selected_transshipment
    vans = [
        van_id
        for van_id, home in sorted(state.van_home.items())
        if int(home) == int(selected)
    ]
    launch_van, recovery_van = vans[:2]
    recovery_node, customer = data.customers[:2]
    remaining = [item for item in data.customers if item not in {recovery_node, customer}]
    state.van_routes = {
        launch_van: [selected, *remaining, selected],
        recovery_van: [selected, recovery_node, selected],
    }
    state.sync_primary_van_route()
    state.drone_sorties = []
    state.service_mode = {item: "van" for item in data.customers}
    state.service_mode[customer] = "unassigned"
    state.unassigned = [customer]
    data.drone_distance_matrix[selected, customer] = 1.0
    data.drone_distance_matrix[customer, recovery_node] = 1.0
    data.drone_distance_matrix[customer, selected] = 100.0
    data.drone_distance_matrix[recovery_node, customer] = 100.0
    return {"state": state, "rng_state": np.random.default_rng(2026).bit_generator.state, "data": data, "config": config}


def load_fixture(rt: dict[str, Any], fixture_kind: str, fixture_path: Path | None):
    if fixture_kind == "small":
        return small_fixture(rt)
    if fixture_path is None:
        raise ValueError("heavy fixture path is required")
    with fixture_path.open("rb") as handle:
        return pickle.load(handle)


def semantic_trace(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    keys = (
        "round", "state_revision", "customer_id", "raw_candidate_count",
        "unique_candidate_count", "van_candidate_count", "drone_candidate_count",
        "best_move_identity", "best_delta", "second_move_identity", "second_delta",
        "regret", "single_candidate", "customer_priority_key", "selected_customer",
        "selected",
    )
    return [{key: safe(row.get(key)) for key in keys} for row in rows]


def profile_summary(profile: dict[str, Any]) -> dict[str, Any]:
    repair = profile.get("repair", {}).get("regret_repair", {})
    calls = int(profile.get("compute_timing_calls", 0))
    hits = int(profile.get("compute_timing_cache_hits", 0))
    return {
        "raw": int(repair.get("candidate_count", 0)),
        "hard_feasible": int(repair.get("feasible_candidate_count", 0)),
        "van_raw": int(repair.get("van_candidate_count", 0)),
        "drone_raw": int(repair.get("drone_candidate_count", 0)),
        "objective_calls": int(profile.get("objective_calls", 0)),
        "objective_cache_hits": int(profile.get("objective_cache_hits", 0)),
        "checker_calls": int(profile.get("check_solution_feasible_calls", 0)),
        "checker_cache_hits": int(profile.get("check_solution_feasible_cache_hits", 0)),
        "timing_function_calls": calls,
        "timing_requests": int(profile.get("compute_timing_requests", calls)),
        "timing_cache_hits": hits,
        "timing_context_hits": int(profile.get("compute_timing_context_hits", 0)),
        "timing_actual_executions": int(profile.get("compute_timing_actual_executions", calls - hits)),
        "physical_route_derivations": int(profile.get("physical_route_derivation_executions", calls - hits)),
        "carrier_sortie_derivations": int(profile.get("carrier_sortie_derivation_executions", calls - hits)),
        "state_copy_calls": int(profile.get("state_copy_calls", 0)),
        "state_signature_calls": int(profile.get("state_signature_calls", 0)),
        "state_signature_time": float(profile.get("state_signature_time_total", 0.0)),
        "contexts_built": int(profile.get("evaluation_contexts_built", 0)),
        "context_active_end": int(profile.get("evaluation_context_active", 0)),
        "context_peak_active": int(profile.get("evaluation_context_peak_active", 0)),
        "contexts_closed": int(profile.get("evaluation_contexts_closed", 0)),
    }


def repaired_oracle(rt: dict[str, Any], repaired, rng, data, config, trace):
    total, breakdown = rt["objective"].objective(repaired, data, config)
    feasible, violations = rt["feasibility"].check_solution_feasible(repaired, data, config)
    return {
        "fingerprint": state_fingerprint(repaired),
        "objective": float(total),
        "checker": bool(feasible),
        "violations": list(violations),
        "rng_state": safe(rng.bit_generator.state),
        "trace": semantic_trace(trace),
        "first_best": [safe(row.get("best_move_identity")) for row in trace],
        "second_best": [safe(row.get("second_move_identity")) for row in trace],
        "regrets": [row.get("regret") for row in trace],
        "selected_customers": [int(row["customer_id"]) for row in trace if row.get("selected")],
        "selected_moves": [safe(row.get("best_move_identity")) for row in trace if row.get("selected")],
        "breakdown": safe(breakdown),
    }


def run_regret(rt: dict[str, Any], fixture: dict[str, Any], *, audit_candidates: bool):
    operators = rt["operators"]
    alns_profile = rt["alns_profile"]
    state = fixture["state"].copy()
    data = fixture["data"]
    config = fixture["config"]
    rng = rng_from_state(fixture["rng_state"])
    trace: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []
    original_scorer = operators._score_regret_moves_with_exact_objective_delta
    original_timing = rt["feasibility"].compute_timing
    revision_by_signature: dict[str, int] = {}
    authoritative_timing_hashes: dict[int, str] = {}
    authoritative_timing_snapshots: dict[int, Any] = {}
    timing_snapshot_indices = {16919, 17132, 17333, 17558}

    if audit_candidates:
        @functools.wraps(original_timing)
        def captured_timing(timing_state, *args, **kwargs):
            result = original_timing(timing_state, *args, **kwargs)
            # `position_hint_fallbacks` is a checker diagnostic appended after
            # formal timing.  A legacy timing-cache hit may return the same dict
            # with that diagnostic already attached; it is not a timing fact.
            formal_timing = {
                key: value
                for key, value in result.items()
                if key != "position_hint_fallbacks"
            }
            authoritative_timing_hashes[id(timing_state)] = digest(formal_timing)
            authoritative_timing_snapshots[id(timing_state)] = safe(formal_timing)
            return result

        rt["feasibility"].compute_timing = captured_timing

        def audit_scorer(customer, moves, base_state, data_arg, config_arg):
            objective_kwargs = (
                {"use_result_cache": False}
                if "use_result_cache" in rt["objective"].objective.__annotations__
                else {}
            )
            base_cost, _ = rt["objective"].objective(
                base_state.copy(), data_arg, config_arg, **objective_kwargs
            )
            base_key = state_fingerprint(base_state)
            revision = revision_by_signature.setdefault(base_key, len(revision_by_signature) + 1)
            scored = []
            for move in moves:
                candidate = base_state.copy()
                candidate_move = operators._copy_move(move)
                move_identity = safe(operators._regret_move_identity(customer, move, base_state))
                operators._apply_move(candidate, customer, candidate_move)
                candidate_fingerprint = state_fingerprint(candidate)
                evaluator = getattr(operators, "evaluate_candidate_objective", rt["objective"].objective)
                candidate_cost, breakdown = evaluator(candidate, data_arg, config_arg)
                row = {
                    "revision": revision,
                    "customer": int(customer),
                    "move_identity": move_identity,
                    "candidate_fingerprint": candidate_fingerprint,
                    "objective": float(candidate_cost),
                    "feasible": bool(breakdown.get("feasible", False)),
                    "violations_hash": digest(breakdown.get("violations", [])),
                    "timing_hash": authoritative_timing_hashes[id(candidate)],
                }
                if len(candidates) in timing_snapshot_indices:
                    row["timing_snapshot"] = authoritative_timing_snapshots[id(candidate)]
                candidates.append(row)
                scored.append(operators._copy_move(move, cost=float(candidate_cost - base_cost)))
            return scored
        operators._score_regret_moves_with_exact_objective_delta = audit_scorer

    alns_profile.reset_profile()
    try:
        with MemorySampler() as memory:
            started = time.perf_counter()
            repaired = operators.regret_repair(
                state, rng, data, config, trace_collector=trace.append
            )
            wall = time.perf_counter() - started
        profile = alns_profile.snapshot_profile()
    finally:
        operators._score_regret_moves_with_exact_objective_delta = original_scorer
        rt["feasibility"].compute_timing = original_timing
    return {
        "wall_seconds": wall,
        "peak_working_set_bytes": memory.peak_working_set,
        "peak_private_bytes": memory.peak_private,
        "profile": profile_summary(profile),
        "oracle": repaired_oracle(rt, repaired, rng, data, config, trace),
        "candidates": candidates,
    }


def run_solver(rt: dict[str, Any]):
    config = rt["build_config"](
        num_customers=10, num_orders=10, num_transshipments=2,
        num_containers=1, iterations=5, seed=4, operator_mode="paper_mode",
    )
    data = rt["generate_toy_data"](config)
    operators = rt["operators"]
    original = operators.REPAIR_OPERATORS["regret_repair"]
    durations: list[float] = []

    @functools.wraps(original)
    def timed(*args, **kwargs):
        started = time.perf_counter()
        try:
            return original(*args, **kwargs)
        finally:
            durations.append(time.perf_counter() - started)

    operators.REPAIR_OPERATORS["regret_repair"] = timed
    rt["alns_profile"].reset_profile()
    try:
        with MemorySampler() as memory:
            started = time.perf_counter()
            result = rt["alns_solver"].run_c_alns(data, config)
            wall = time.perf_counter() - started
    finally:
        operators.REPAIR_OPERATORS["regret_repair"] = original
    total, breakdown = rt["objective"].objective(result.best_state, data, config)
    feasible, violations = rt["feasibility"].check_solution_feasible(result.best_state, data, config)
    history_keys = (
        "iteration", "action_id", "destroy", "repair", "accepted",
        "candidate_feasible", "current_cost", "candidate_cost", "best_cost",
        "operator_mode", "action_registry_fingerprint",
    )
    return {
        "wall_seconds": wall,
        "regret_total_seconds": sum(durations),
        "regret_durations": durations,
        "regret_share": sum(durations) / wall if wall else 0.0,
        "regret_p50": percentile(durations, 50),
        "regret_p90": percentile(durations, 90),
        "regret_p95": percentile(durations, 95),
        "peak_working_set_bytes": memory.peak_working_set,
        "peak_private_bytes": memory.peak_private,
        "profile": profile_summary(result.profile),
        "semantics": {
            "action_history": [int(row["action_id"]) for row in result.history],
            "history": [{key: safe(row.get(key)) for key in history_keys} for row in result.history],
            "objective": float(total),
            "fingerprint": state_fingerprint(result.best_state),
            "checker": bool(feasible),
            "violations": list(violations),
            "breakdown": safe(breakdown),
        },
    }


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(safe(payload), ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--package-root", type=Path, required=True)
    parser.add_argument("--mode", choices=("capture-heavy", "regret", "solver"), required=True)
    parser.add_argument("--fixture-kind", choices=("heavy", "small"), default="heavy")
    parser.add_argument("--fixture", type=Path)
    parser.add_argument("--audit-candidates", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rt = load_runtime(args.package_root)
    if args.mode == "capture-heavy":
        payload = capture_heavy(rt, args.output)
        print(json.dumps(payload), flush=True)
        return
    if args.mode == "solver":
        payload = run_solver(rt)
    else:
        fixture = load_fixture(rt, args.fixture_kind, args.fixture)
        payload = run_regret(rt, fixture, audit_candidates=args.audit_candidates)
    write_json(args.output, payload)
    print(json.dumps({"output": str(args.output), "wall_seconds": payload["wall_seconds"]}), flush=True)


if __name__ == "__main__":
    main()
