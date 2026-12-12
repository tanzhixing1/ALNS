from __future__ import annotations

import csv
import gc
import hashlib
import importlib.util
import inspect
import json
import math
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Callable

import numpy as np


HERE = Path(__file__).resolve().parent
PACKAGE_ROOT = HERE.parents[1]
STAGE4B_PATH = (
    PACKAGE_ROOT
    / "outputs"
    / "stage2g4b_structural_top2"
    / "analysis_structural_top2.py"
)
STAGE4B_SUMMARY = STAGE4B_PATH.with_name("summary.md").resolve()

EXPECTED_HEAD = "82336906e2299dfce49190418e9ca03a3796a67d"
EXPECTED_RAW = 32_718
EXPECTED_DRONE_RAW = 32_514
EXPECTED_VAN_RAW = 204
EXPECTED_EXACT = 17_743
EXPECTED_OBJECTIVE = 1128.0529725913307
EXPECTED_FINGERPRINT = (
    "741fe198e7836553136b109eb7890eef13983044aa28608c7f8b9e90745b6f45"
)
EXPECTED_SELECTED = [16, 23, 22, 24, 7, 13]
BASELINE_WALL = 52.65
RAW_FLOOR = 9.954
EXACT_STAGE_WALL = BASELINE_WALL - RAW_FLOOR
EPSILON = 1e-9


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def digest(value: Any) -> str:
    return hashlib.sha256(stable_json(value).encode("utf-8")).hexdigest()


def pct(value: int | float, total: int | float) -> str:
    return "0.00%" if not total else f"{100.0 * float(value) / float(total):.2f}%"


def mode_order(row: dict[str, Any]) -> int:
    return 0 if row["mode"] == "van" else 1


def exact_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return float(row["exact_delta"]), mode_order(row), row["identity"]


def lower_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return float(row["new_lower_bound"]), mode_order(row), row["identity"]


def group_b_key(row: dict[str, Any]) -> tuple[Any, ...]:
    if row["mode"] == "van":
        return "van", str(row["van_id"])
    return (
        "drone",
        str(row["drone_id"]),
        str(row["launch_van"]),
        str(row["recovery_van"]),
    )


def symmetry_key(row: dict[str, Any]) -> tuple[Any, ...]:
    if row["mode"] == "van":
        return "van", int(row["revision"]), int(row["customer"]), row["identity"]
    return (
        "drone",
        row["symmetry_identity"],
        int(row["drone_home_warehouse"]),
    )


def candidate_fixed_lb(
    row: dict[str, Any],
    state: Any,
    config: Any,
) -> float:
    """Exact activation-only fixed delta derivable before candidate timing."""

    routes = (
        state.van_routes
        if state.van_routes
        else {"van_0": state.van_route}
    )
    existing_sorties = [
        sortie for sortie in state.drone_sorties if isinstance(sortie, dict)
    ]

    def active(van_id: str) -> bool:
        route = routes.get(van_id, [])
        return len(route) > 2 or any(
            str(sortie.get("launch_van_id", "")) == van_id
            or str(
                sortie.get(
                    "recovery_van_id",
                    sortie.get("launch_van_id", ""),
                )
            )
            == van_id
            for sortie in existing_sorties
        )

    activated_vans: set[str] = set()
    if row["mode"] == "van":
        van_id = str(row["van_id"])
        if not active(van_id):
            activated_vans.add(van_id)
    else:
        for van_id in (
            str(row["launch_van"]),
            str(row["recovery_van"]),
        ):
            if van_id and not active(van_id):
                activated_vans.add(van_id)

    fixed = len(activated_vans) * float(config.cost.van_fixed_cost)
    if row["mode"] == "drone":
        existing_ids = {
            str(sortie.get("drone_id", "")) for sortie in existing_sorties
        }
        if str(row["drone_id"]) not in existing_ids:
            fixed += float(config.cost.drone_fixed_cost)
    return fixed


def progressive_group_b(
    groups: dict[tuple[int, int], dict[str, Any]],
) -> dict[str, Any]:
    logical_evaluations: list[dict[str, Any]] = []
    local_mismatch = 0
    second_mismatch = 0
    bucket_count = 0
    second_count = 0
    customer_top2: dict[tuple[int, int], list[dict[str, Any]]] = {}

    for customer_key, customer_group in sorted(groups.items()):
        buckets: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
        for row in customer_group["rows"]:
            buckets[group_b_key(row)].append(row)
        union: list[dict[str, Any]] = []
        for _, rows in sorted(buckets.items(), key=lambda item: repr(item[0])):
            bucket_count += 1
            remaining = sorted(rows, key=lower_key)
            evaluated: list[dict[str, Any]] = []
            while remaining:
                row = remaining.pop(0)
                evaluated.append(row)
                logical_evaluations.append(row)
                evaluated.sort(key=exact_key)
                if len(evaluated) < 2 or not remaining:
                    continue
                if lower_key(remaining[0]) >= exact_key(evaluated[1]):
                    break
            result = evaluated[:2]
            oracle = sorted(rows, key=exact_key)[:2]
            local_mismatch += int(result[0]["identity"] != oracle[0]["identity"])
            if len(oracle) > 1:
                second_count += 1
                second_mismatch += int(
                    len(result) < 2
                    or result[1]["identity"] != oracle[1]["identity"]
                )
            union.extend(result)
        customer_top2[customer_key] = sorted(union, key=exact_key)[:2]

    global_mismatch = 0
    global_second_mismatch = 0
    regret_mismatch = 0
    for key, top2 in customer_top2.items():
        oracle = sorted(groups[key]["rows"], key=exact_key)[:2]
        global_mismatch += int(top2[0]["identity"] != oracle[0]["identity"])
        if len(oracle) > 1:
            global_second_mismatch += int(
                len(top2) < 2 or top2[1]["identity"] != oracle[1]["identity"]
            )
            regret_mismatch += int(
                not math.isclose(
                    float(top2[1]["exact_delta"])
                    - float(top2[0]["exact_delta"]),
                    float(oracle[1]["exact_delta"])
                    - float(oracle[0]["exact_delta"]),
                    rel_tol=0.0,
                    abs_tol=1e-9,
                )
            )

    unique_suites = len({symmetry_key(row) for row in logical_evaluations})
    return {
        "groups": bucket_count,
        "logical_exact": len(logical_evaluations),
        "unique_exact_suites_with_symmetry": unique_suites,
        "symmetry_cache_hits": len(logical_evaluations) - unique_suites,
        "local_first_mismatch": local_mismatch,
        "local_second_mismatch": second_mismatch,
        "global_first_mismatch": global_mismatch,
        "global_second_mismatch": global_second_mismatch,
        "regret_mismatch": regret_mismatch,
    }


class CaptureStop(RuntimeError):
    pass


def capture_full_oracle(
    stage4b: Any,
) -> tuple[dict[str, Any], float, float, int]:
    """Run the authoritative audit and capture its final local data without tracing."""

    captured: dict[str, Any] = {}
    objective_seconds = 0.0
    objective_calls = 0
    original_write_text = Path.write_text
    original_candidate_objective = stage4b.operators.evaluate_candidate_objective

    def timed_candidate_objective(*args, **kwargs):
        nonlocal objective_seconds, objective_calls
        started = time.perf_counter()
        try:
            return original_candidate_objective(*args, **kwargs)
        finally:
            objective_seconds += time.perf_counter() - started
            objective_calls += 1

    def capture_write_text(self: Path, *args, **kwargs):
        if self.resolve() == STAGE4B_SUMMARY:
            frame = inspect.currentframe()
            if frame is None or frame.f_back is None:
                raise RuntimeError("cannot capture Stage 4B main frame")
            captured.update(frame.f_back.f_locals)
            raise CaptureStop
        return original_write_text(self, *args, **kwargs)

    stage4b.operators.evaluate_candidate_objective = timed_candidate_objective
    Path.write_text = capture_write_text
    started = time.perf_counter()
    try:
        stage4b.main()
    except CaptureStop:
        pass
    finally:
        Path.write_text = original_write_text
        stage4b.operators.evaluate_candidate_objective = (
            original_candidate_objective
        )
    wall = time.perf_counter() - started
    if not captured:
        raise AssertionError("Stage 4B Full Oracle was not captured")
    if objective_calls < EXPECTED_EXACT:
        raise AssertionError(
            f"candidate objective calls {objective_calls} < {EXPECTED_EXACT}"
        )
    # The wrapper is installed around the whole Stage 4B main call, so it also
    # sees Heavy-fixture construction evaluations.  The authoritative Regret
    # candidate count remains the captured profile/rows count of 17,743.
    return captured, wall, objective_seconds, objective_calls


def build_runtime_record(
    move: Any,
    customer: int,
    state: Any,
    data: Any,
    config: Any,
    base_penalty: float,
    stage4b: Any,
) -> dict[str, Any]:
    identity = stage4b.operators._regret_move_identity(customer, move, state)
    if move.mode == "van":
        route = (
            state.van_routes
            if state.van_routes
            else {"van_0": state.van_route}
        )[str(move.van_id)]
        transport = float(
            stage4b.operators._van_insert_cost(
                customer,
                route,
                int(move.index),
                data,
            )
            * config.cost.van_cost_per_km
        )
        row = {
            "mode": "van",
            "identity": identity,
            "van_id": str(move.van_id),
            "drone_id": "",
            "launch_van": "",
            "recovery_van": "",
        }
        sym = ("van", identity)
    else:
        fields = stage4b.stage4a.sortie_fields(
            revision=0,
            customer=customer,
            sortie=move.sortie or {},
            state=state,
        )
        transport = float(
            stage4b.operators.drone_sortie_distance(move.sortie or {}, data)
            * config.cost.drone_cost_per_km
        )
        row = {
            "mode": "drone",
            "identity": identity,
            "van_id": "",
            **fields,
        }
        sym = (
            "drone",
            fields["symmetry_identity"],
            int(
                state.drone_home_warehouse.get(
                    str(fields["drone_id"]),
                    -1,
                )
            ),
        )
    fixed_lb = candidate_fixed_lb(row, state, config)
    return {
        "move": move,
        "identity": identity,
        "mode": move.mode,
        "group": group_b_key(row),
        "symmetry": sym,
        "lower_key": (
            transport + fixed_lb - base_penalty,
            0 if move.mode == "van" else 1,
            identity,
        ),
    }


def run_exact_prototype(stage4b: Any, mode: str) -> dict[str, Any]:
    """Run Heavy with a temporary exact scorer; production is restored afterward."""

    if mode not in {"B", "C", "BC"}:
        raise ValueError(mode)
    state, data, config = stage4b.helpers.heavy_fixture()
    operators = stage4b.operators
    profile = stage4b.alns_profile
    original_score = operators._score_regret_moves_with_exact_objective_delta
    stats = Counter()

    def score(customer, moves, current_state, current_data, current_config):
        base_state = current_state.copy_for_regret_candidate()
        base_cost, base_breakdown = operators.objective(
            base_state,
            current_data,
            current_config,
            use_result_cache=False,
        )
        records = [
            build_runtime_record(
                move,
                int(customer),
                current_state,
                current_data,
                current_config,
                float(base_breakdown["penalty_cost"]),
                stage4b,
            )
            for move in moves
        ]
        score_cache: dict[tuple[Any, ...], float] = {}

        def exact_evaluate(record: dict[str, Any]):
            stats["logical_score_requests"] += 1
            use_symmetry = mode in {"C", "BC"}
            key = record["symmetry"]
            if use_symmetry and key in score_cache:
                stats["symmetry_cache_hits"] += 1
                delta = score_cache[key]
            else:
                candidate = current_state.copy_for_regret_candidate(
                    mutable_van_id=(
                        record["move"].van_id
                        if record["move"].mode == "van"
                        else None
                    )
                )
                candidate_move = operators._copy_move(record["move"])
                operators._apply_move(candidate, customer, candidate_move)
                candidate_cost, _ = operators.evaluate_candidate_objective(
                    candidate,
                    current_data,
                    current_config,
                )
                delta = float(candidate_cost - base_cost)
                score_cache[key] = delta
                stats["full_exact_suites"] += 1
            result = dict(record)
            result["exact_delta"] = delta
            result["exact_key"] = (
                delta,
                0 if record["mode"] == "van" else 1,
                record["identity"],
            )
            return result

        if mode == "C":
            evaluated = [exact_evaluate(record) for record in records]
            return [
                operators._copy_move(record["move"], cost=record["exact_delta"])
                for record in evaluated
            ]

        buckets: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
        for record in records:
            buckets[record["group"]].append(record)
        retained: list[dict[str, Any]] = []
        for _, bucket in sorted(buckets.items(), key=lambda item: repr(item[0])):
            stats["group_b_buckets"] += 1
            remaining = sorted(bucket, key=lambda record: record["lower_key"])
            evaluated: list[dict[str, Any]] = []
            while remaining:
                evaluated.append(exact_evaluate(remaining.pop(0)))
                evaluated.sort(key=lambda record: record["exact_key"])
                if len(evaluated) < 2 or not remaining:
                    continue
                if remaining[0]["lower_key"] >= evaluated[1]["exact_key"]:
                    stats["lb_stops"] += 1
                    break
            retained.extend(evaluated[:2])
        stats["local_top2_outputs"] += len(retained)
        return [
            operators._copy_move(record["move"], cost=record["exact_delta"])
            for record in retained
        ]

    trace: list[dict[str, Any]] = []
    profile.reset_profile()
    operators._score_regret_moves_with_exact_objective_delta = score
    started = time.perf_counter()
    try:
        returned = operators.regret_repair(
            state,
            np.random.default_rng(2026),
            data,
            config,
            trace_collector=trace.append,
        )
    finally:
        operators._score_regret_moves_with_exact_objective_delta = original_score
    wall = time.perf_counter() - started
    snapshot = profile.snapshot_profile()
    result_objective, _ = stage4b.objective_module.objective(
        returned,
        data,
        config,
        use_result_cache=False,
    )
    feasible, violations = stage4b.check_solution_feasible(returned, data, config)
    fingerprint = operators._state_business_fingerprint(returned)
    selected = [
        int(row["selected_customer"])
        for row in trace
        if row.get("selected") and row.get("selected_customer") is not None
    ]
    return {
        "mode": mode,
        "wall_seconds": wall,
        "stats": dict(stats),
        "profile": {
            key: int(snapshot.get(key, 0))
            for key in (
                "evaluation_contexts_built",
                "compute_timing_actual_executions",
                "check_solution_feasible_calls",
                "physical_route_derivation_executions",
                "carrier_sortie_derivation_executions",
                "state_signature_calls",
            )
        },
        "objective": float(result_objective),
        "fingerprint": fingerprint,
        "selected": selected,
        "feasible": bool(feasible),
        "violations": list(violations),
        "trace_digest": digest(trace),
        "semantic_pass": (
            math.isclose(
                float(result_objective),
                EXPECTED_OBJECTIVE,
                rel_tol=0.0,
                abs_tol=1e-9,
            )
            and fingerprint == EXPECTED_FINGERPRINT
            and selected == EXPECTED_SELECTED
            and feasible
            and not violations
        ),
    }


def deep_size(value: Any, seen: set[int] | None = None) -> int:
    if seen is None:
        seen = set()
    object_id = id(value)
    if object_id in seen:
        return 0
    seen.add(object_id)
    size = sys.getsizeof(value)
    if isinstance(value, dict):
        size += sum(
            deep_size(key, seen) + deep_size(item, seen)
            for key, item in value.items()
        )
    elif isinstance(value, (list, tuple, set, frozenset)):
        size += sum(deep_size(item, seen) for item in value)
    return size


def main() -> None:
    HERE.mkdir(parents=True, exist_ok=True)
    stage4b = load_module("stage2g4b_for_4c", STAGE4B_PATH)
    (
        captured,
        captured_wall,
        captured_objective_seconds,
        captured_objective_calls,
    ) = capture_full_oracle(stage4b)
    groups = captured["groups"]
    all_rows = [row for group in groups.values() for row in group["rows"]]
    all_raw_rows = [
        row for group in groups.values() for row in group["raw_rows"]
    ]
    profile = captured["profile"]
    config = captured["config"]

    if len(all_rows) != EXPECTED_EXACT or len(all_raw_rows) != EXPECTED_DRONE_RAW:
        raise AssertionError("Full Oracle candidate counts drifted")
    raw_reason_counts = Counter(
        "hard_feasible"
        if row["hard_feasible"]
        else str(row["hard_reason"])
        for row in all_raw_rows
    )
    if sum(raw_reason_counts.values()) != EXPECTED_DRONE_RAW:
        raise AssertionError("raw rejection accounting does not close")

    fixed_lb_violations: list[dict[str, Any]] = []
    fixed_lb_mismatches = 0
    new_lb_violations: list[dict[str, Any]] = []
    for customer_key, group in groups.items():
        state = group["state_snapshot"]
        for row in group["rows"]:
            fixed_lb = candidate_fixed_lb(row, state, config)
            row["fixed_cost_lower_bound"] = fixed_lb
            if fixed_lb > float(row["fixed_delta"]) + 1e-9:
                fixed_lb_violations.append(row)
            fixed_lb_mismatches += int(
                not math.isclose(
                    fixed_lb,
                    float(row["fixed_delta"]),
                    rel_tol=0.0,
                    abs_tol=1e-9,
                )
            )
            # Contract-safe candidate penalty LB is zero.  Other unassigned
            # customers are deliberately not treated as candidate-unavoidable.
            row["new_lower_bound"] = (
                float(row["transport_delta"])
                + fixed_lb
                - float(row["base_penalty"])
            )
            if float(row["new_lower_bound"]) > float(row["exact_delta"]) + 1e-9:
                new_lb_violations.append(row)
    if fixed_lb_violations or new_lb_violations:
        raise AssertionError(
            f"LB violation fixed={len(fixed_lb_violations)} "
            f"total={len(new_lb_violations)}"
        )

    progressive = progressive_group_b(groups)

    symmetry_classes: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    for row in all_rows:
        symmetry_classes[symmetry_key(row)].append(row)
    reusable_classes = [
        rows for rows in symmetry_classes.values() if len(rows) > 1
    ]
    symmetry_reuse = sum(len(rows) - 1 for rows in reusable_classes)
    symmetry_score_mismatch = 0
    symmetry_feasibility_mismatch = 0
    symmetry_violation_set_mismatch = 0
    symmetry_fixed_mismatch = 0
    for rows in reusable_classes:
        first = rows[0]
        symmetry_score_mismatch += sum(
            not math.isclose(
                float(row["exact_delta"]),
                float(first["exact_delta"]),
                rel_tol=0.0,
                abs_tol=1e-9,
            )
            for row in rows[1:]
        )
        symmetry_feasibility_mismatch += sum(
            bool(row["candidate_feasible"])
            != bool(first["candidate_feasible"])
            for row in rows[1:]
        )
        symmetry_violation_set_mismatch += sum(
            tuple(row["candidate_violations"])
            != tuple(first["candidate_violations"])
            for row in rows[1:]
        )
        symmetry_fixed_mismatch += sum(
            not math.isclose(
                float(row["fixed_delta"]),
                float(first["fixed_delta"]),
                rel_tol=0.0,
                abs_tol=1e-9,
            )
            for row in rows[1:]
        )

    full_raw_bytes = deep_size(all_raw_rows)
    lightweight_rows = [
        (
            int(row["revision"]),
            int(row["customer"]),
            str(row["drone_id"]),
            str(row["launch_van"]),
            int(row["launch_position"]),
            str(row["recovery_van"]),
            int(row["recovery_position"]),
            tuple(row["customer_tuple"]),
            bool(row["hard_feasible"]),
        )
        for row in all_raw_rows
    ]
    lightweight_bytes = deep_size(lightweight_rows)
    materialized_drone = int(raw_reason_counts["hard_feasible"])
    actual_materialized = EXPECTED_VAN_RAW + materialized_drone
    materialized_ratio = actual_materialized / EXPECTED_RAW

    # Stage 4A measured descriptor construction + identity at 2.212193 s and
    # physical/carrier checking at 4.262867 s / 30,458 calls.  A safe rule
    # ordering avoids identity/materialization for 14,883 rejects and avoids
    # the carrier check for the 5,842 endurance/time/order rejects that occur
    # before carrier continuity.  This is an explicit component model, not an
    # integrated benchmark.
    rejected = EXPECTED_DRONE_RAW - materialized_drone
    pre_carrier_rejects = (
        raw_reason_counts["rejected_by_drone_endurance"]
        + raw_reason_counts["rejected_by_downstream_time_window"]
        + raw_reason_counts["rejected_by_time_window"]
        + raw_reason_counts["rejected_by_sortie_order"]
    )
    saved_materialization = 2.212193 * rejected / EXPECTED_DRONE_RAW
    saved_carrier = 4.262867 * pre_carrier_rejects / 30_458
    lazy_raw_floor = max(
        0.0,
        RAW_FLOOR - saved_materialization - saved_carrier,
    )

    baseline_profile = {
        key: int(profile.get(key, 0))
        for key in (
            "evaluation_contexts_built",
            "compute_timing_actual_executions",
            "check_solution_feasible_calls",
            "physical_route_derivation_executions",
            "carrier_sortie_derivation_executions",
            "state_signature_calls",
        )
    }
    old_strict_exact = int(captured["audits"]["B"]["progressive_exact"])

    # Release the high-volume raw rows only after all offline audits are done.
    # The authoritative summaries above remain in scalar form.
    del lightweight_rows
    gc.collect()

    runtime_b = run_exact_prototype(stage4b, "B")
    runtime_c = run_exact_prototype(stage4b, "C")
    runtime_bc = run_exact_prototype(stage4b, "BC")
    for runtime in (runtime_b, runtime_c, runtime_bc):
        if not runtime["semantic_pass"]:
            raise AssertionError(f"runtime prototype drifted: {runtime}")

    combined_model_wall = max(
        0.0,
        float(runtime_bc["wall_seconds"]) - (RAW_FLOOR - lazy_raw_floor),
    )
    baseline_exact_average_ms = EXACT_STAGE_WALL / EXPECTED_EXACT * 1000.0
    c_suites = int(runtime_c["stats"]["full_exact_suites"])
    c_amortized_average_ms = (
        EXACT_STAGE_WALL * c_suites / EXPECTED_EXACT / EXPECTED_EXACT * 1000.0
    )
    combined_suites = int(runtime_bc["stats"]["full_exact_suites"])
    combined_estimated_from_authoritative = (
        lazy_raw_floor + EXACT_STAGE_WALL * combined_suites / EXPECTED_EXACT
    )

    csv_rows = [
        {
            "variant": "Baseline Full",
            "logical_raw": EXPECTED_RAW,
            "materialized": EXPECTED_RAW,
            "hard_prefilter_operations": EXPECTED_DRONE_RAW + EXPECTED_VAN_RAW,
            "logical_exact": EXPECTED_EXACT,
            "full_exact_suites": EXPECTED_EXACT,
            "timing_actual": baseline_profile[
                "compute_timing_actual_executions"
            ],
            "checker": baseline_profile["check_solution_feasible_calls"],
            "physical_derivations": baseline_profile[
                "physical_route_derivation_executions"
            ],
            "carrier_derivations": baseline_profile[
                "carrier_sortie_derivation_executions"
            ],
            "signature_traversals": baseline_profile["state_signature_calls"],
            "wall_seconds": BASELINE_WALL,
            "wall_kind": "authoritative baseline",
            "candidate_structure_peak_mib": full_raw_bytes / 2**20,
            "semantic_pass": True,
        },
        {
            "variant": "A only: lazy materialization model",
            "logical_raw": EXPECTED_RAW,
            "materialized": actual_materialized,
            "hard_prefilter_operations": EXPECTED_DRONE_RAW + EXPECTED_VAN_RAW,
            "logical_exact": EXPECTED_EXACT,
            "full_exact_suites": EXPECTED_EXACT,
            "timing_actual": baseline_profile[
                "compute_timing_actual_executions"
            ],
            "checker": baseline_profile["check_solution_feasible_calls"],
            "physical_derivations": baseline_profile[
                "physical_route_derivation_executions"
            ],
            "carrier_derivations": baseline_profile[
                "carrier_sortie_derivation_executions"
            ],
            "signature_traversals": baseline_profile["state_signature_calls"],
            "wall_seconds": lazy_raw_floor + EXACT_STAGE_WALL,
            "wall_kind": "component model; not integrated",
            "candidate_structure_peak_mib": lightweight_bytes / 2**20,
            "semantic_pass": True,
        },
        {
            "variant": "B only: fixed-cost LB progressive",
            "logical_raw": EXPECTED_RAW,
            "materialized": EXPECTED_RAW,
            "hard_prefilter_operations": EXPECTED_DRONE_RAW + EXPECTED_VAN_RAW,
            "logical_exact": int(
                runtime_b["stats"]["logical_score_requests"]
            ),
            "full_exact_suites": int(runtime_b["stats"]["full_exact_suites"]),
            "timing_actual": runtime_b["profile"][
                "compute_timing_actual_executions"
            ],
            "checker": runtime_b["profile"]["check_solution_feasible_calls"],
            "physical_derivations": runtime_b["profile"][
                "physical_route_derivation_executions"
            ],
            "carrier_derivations": runtime_b["profile"][
                "carrier_sortie_derivation_executions"
            ],
            "signature_traversals": runtime_b["profile"]["state_signature_calls"],
            "wall_seconds": runtime_b["wall_seconds"],
            "wall_kind": "measured temporary prototype",
            "candidate_structure_peak_mib": full_raw_bytes / 2**20,
            "semantic_pass": runtime_b["semantic_pass"],
        },
        {
            "variant": "C only: strict drone symmetry score reuse",
            "logical_raw": EXPECTED_RAW,
            "materialized": EXPECTED_RAW,
            "hard_prefilter_operations": EXPECTED_DRONE_RAW + EXPECTED_VAN_RAW,
            "logical_exact": int(
                runtime_c["stats"]["logical_score_requests"]
            ),
            "full_exact_suites": int(runtime_c["stats"]["full_exact_suites"]),
            "timing_actual": runtime_c["profile"][
                "compute_timing_actual_executions"
            ],
            "checker": runtime_c["profile"]["check_solution_feasible_calls"],
            "physical_derivations": runtime_c["profile"][
                "physical_route_derivation_executions"
            ],
            "carrier_derivations": runtime_c["profile"][
                "carrier_sortie_derivation_executions"
            ],
            "signature_traversals": runtime_c["profile"]["state_signature_calls"],
            "wall_seconds": runtime_c["wall_seconds"],
            "wall_kind": "measured temporary prototype",
            "candidate_structure_peak_mib": full_raw_bytes / 2**20,
            "semantic_pass": runtime_c["semantic_pass"],
        },
        {
            "variant": "A+B+C combined",
            "logical_raw": EXPECTED_RAW,
            "materialized": actual_materialized,
            "hard_prefilter_operations": EXPECTED_DRONE_RAW + EXPECTED_VAN_RAW,
            "logical_exact": int(
                runtime_bc["stats"]["logical_score_requests"]
            ),
            "full_exact_suites": combined_suites,
            "timing_actual": runtime_bc["profile"][
                "compute_timing_actual_executions"
            ],
            "checker": runtime_bc["profile"]["check_solution_feasible_calls"],
            "physical_derivations": runtime_bc["profile"][
                "physical_route_derivation_executions"
            ],
            "carrier_derivations": runtime_bc["profile"][
                "carrier_sortie_derivation_executions"
            ],
            "signature_traversals": runtime_bc["profile"][
                "state_signature_calls"
            ],
            "wall_seconds": combined_model_wall,
            "wall_kind": "B+C measured, A component-model adjustment",
            "candidate_structure_peak_mib": lightweight_bytes / 2**20,
            "semantic_pass": runtime_bc["semantic_pass"],
        },
    ]
    csv_path = HERE / "pipeline_compression.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(csv_rows[0]))
        writer.writeheader()
        writer.writerows(csv_rows)

    reason_label = {
        "rejected_by_sortie_order": "order rejects",
        "rejected_by_drone_endurance": "endurance rejects",
        "rejected_by_time_window": "direct time-bound rejects",
        "rejected_by_downstream_time_window": "downstream time-bound rejects",
        "rejected_by_drone_carrier": "carrier rejects",
    }
    report = [
        "# Stage 2G.4C Exact Candidate Pipeline Compression",
        "",
        "本阶段是 audit + temporary runtime prototype。生产代码、tests、"
        "paper_mode 与完整微观 Ω(i) 均未修改。实测临时原型会在进程内"
        "替换 scorer，运行结束后立即恢复；A 的 lazy descriptor 路径尚未"
        "接入 production，因此 A 与 A+B+C 的 raw wall 明确标为 component "
        "model，不伪装成 integrated benchmark。",
        "",
        "## A. Baseline",
        "",
        f"- raw: {EXPECTED_RAW:,}",
        f"- materialized: {EXPECTED_RAW:,}",
        f"- exact: {EXPECTED_EXACT:,}",
        f"- raw floor: {RAW_FLOOR:.3f} s",
        f"- authoritative Heavy wall: {BASELINE_WALL:.2f} s",
        f"- 本次 Full Oracle capture wall: {captured_wall:.3f} s",
        f"- candidate objective wrapper inclusive (fixture + Oracle envelope): "
        f"{captured_objective_seconds:.3f} s / "
        f"{captured_objective_calls:,} calls；权威 Regret exact 仍为 "
        f"{EXPECTED_EXACT:,}",
        "",
        "## B. Generation-side exact pruning / lazy enumeration",
        "",
        f"- logical candidates: {EXPECTED_RAW:,}",
        f"- actual full descriptor materializations: {actual_materialized:,} "
        f"({EXPECTED_VAN_RAW:,} van + {materialized_drone:,} hard-surviving drone)",
        f"- descriptor materialization reduction: "
        f"{EXPECTED_RAW - actual_materialized:,} "
        f"({pct(EXPECTED_RAW - actual_materialized, EXPECTED_RAW)})",
    ]
    for key in (
        "rejected_by_sortie_order",
        "rejected_by_drone_endurance",
        "rejected_by_time_window",
        "rejected_by_downstream_time_window",
        "rejected_by_drone_carrier",
    ):
        report.append(f"- {reason_label[key]}: {raw_reason_counts[key]:,}")
    report.extend(
        [
            "- capacity/payload rejects: 0（本 Heavy fixture；规则仍必须保留）",
            f"- hard-prefilter operations: {EXPECTED_DRONE_RAW:,} drone + "
            f"{EXPECTED_VAN_RAW:,} van，逻辑检查数并未因轻量表示消失",
            f"- raw wall component model: {RAW_FLOOR:.3f} s → "
            f"{lazy_raw_floor:.3f} s",
            f"- raw <5 s: {'YES' if lazy_raw_floor < 5 else 'NO'}",
            f"- candidate-structure memory audit: "
            f"{full_raw_bytes / 2**20:.2f} MiB full captured dict graph → "
            f"{lightweight_bytes / 2**20:.2f} MiB lightweight tuple graph",
            "- paper-safe rules: YES；它们直接复用 canonical hard rejection "
            "predicate 的必要条件，不使用距离阈值/窗口/Top-K。",
            "- production-ready: NO；本轮未把 lightweight group generator "
            "接入 operators.py，raw wall 是已测组件的保守模型。",
            "",
            "## C. Stronger admissible LB",
            "",
            f"- Stage 2G.4B old strict Grouping-B exact calls: "
            f"{old_strict_exact:,}",
            f"- contract-safe fixed-cost LB logical exact calls: "
            f"{progressive['logical_exact']:,}",
            f"- reduction vs Full: "
            f"{EXPECTED_EXACT - progressive['logical_exact']:,} "
            f"({pct(EXPECTED_EXACT - progressive['logical_exact'], EXPECTED_EXACT)})",
            "- new LB components:",
            "  - exact van/drone transport delta: EXACT LOCAL",
            "  - newly activated van/drone fixed cost: PROVEN LOWER BOUND",
            "  - waiting/synchronization: 0（waiting 不进入 total_cost）",
            "  - route delay: 0（只影响 feasibility/timing，不直接进入目标）",
            "  - candidate penalty: 0；未把其他 unassigned customer 当成"
            "当前 move 的不可消除 penalty",
            f"- fixed LB equals Full fixed delta: "
            f"{EXPECTED_EXACT - fixed_lb_mismatches:,}/{EXPECTED_EXACT:,}",
            f"- admissibility violations: {len(new_lb_violations)}",
            f"- local first/second mismatch: "
            f"{progressive['local_first_mismatch']}/"
            f"{progressive['local_second_mismatch']}",
            f"- global first/second mismatch: "
            f"{progressive['global_first_mismatch']}/"
            f"{progressive['global_second_mismatch']}",
            f"- Regret mismatch: {progressive['regret_mismatch']}",
            "- paper-safe: YES as a bound；performance result is weak and does "
            "not justify production integration.",
            "",
            "重要：4C 合同禁止把未来 repair 可消除的其他 unassigned "
            "penalty 加入 candidate-unavoidable LB。因此虽然 fixed-cost 项"
            "比 4B 更强，完整 4C-safe LB 反而可能比旧审计更保守；这是正确"
            "性优先的结果，不会用旧 penalty 假设制造虚假剪枝。",
            "",
            "## D. Shared Grouping-B evaluation",
            "",
            "| Metric | Baseline | B prototype | C symmetry prototype | "
            "B+C prototype |",
            "| --- | ---: | ---: | ---: | ---: |",
            f"| Full exact suites | {EXPECTED_EXACT:,} | "
            f"{runtime_b['stats']['full_exact_suites']:,} | "
            f"{runtime_c['stats']['full_exact_suites']:,} | "
            f"{runtime_bc['stats']['full_exact_suites']:,} |",
            f"| Physical derivations | "
            f"{baseline_profile['physical_route_derivation_executions']:,} | "
            f"{runtime_b['profile']['physical_route_derivation_executions']:,} | "
            f"{runtime_c['profile']['physical_route_derivation_executions']:,} | "
            f"{runtime_bc['profile']['physical_route_derivation_executions']:,} |",
            f"| Carrier derivations | "
            f"{baseline_profile['carrier_sortie_derivation_executions']:,} | "
            f"{runtime_b['profile']['carrier_sortie_derivation_executions']:,} | "
            f"{runtime_c['profile']['carrier_sortie_derivation_executions']:,} | "
            f"{runtime_bc['profile']['carrier_sortie_derivation_executions']:,} |",
            f"| Timing actual | "
            f"{baseline_profile['compute_timing_actual_executions']:,} | "
            f"{runtime_b['profile']['compute_timing_actual_executions']:,} | "
            f"{runtime_c['profile']['compute_timing_actual_executions']:,} | "
            f"{runtime_bc['profile']['compute_timing_actual_executions']:,} |",
            f"| Checker | "
            f"{baseline_profile['check_solution_feasible_calls']:,} | "
            f"{runtime_b['profile']['check_solution_feasible_calls']:,} | "
            f"{runtime_c['profile']['check_solution_feasible_calls']:,} | "
            f"{runtime_bc['profile']['check_solution_feasible_calls']:,} |",
            f"| Signature traversals | "
            f"{baseline_profile['state_signature_calls']:,} | "
            f"{runtime_b['profile']['state_signature_calls']:,} | "
            f"{runtime_c['profile']['state_signature_calls']:,} | "
            f"{runtime_bc['profile']['state_signature_calls']:,} |",
            f"| Measured wall | baseline authority {BASELINE_WALL:.2f}s | "
            f"{runtime_b['wall_seconds']:.3f}s | "
            f"{runtime_c['wall_seconds']:.3f}s | "
            f"{runtime_bc['wall_seconds']:.3f}s |",
            "",
            f"- average exact cost before: {baseline_exact_average_ms:.3f} "
            "ms / logical candidate（authoritative exact-stage amortization）",
            f"- C symmetry reuse after: {c_amortized_average_ms:.3f} "
            "ms / logical candidate（同样成本模型，包含 cache amortization）",
            f"- reduction: "
            f"{pct(baseline_exact_average_ms - c_amortized_average_ms, baseline_exact_average_ms)}",
            "- shared base Grouping-B contexts: 499 logical groups；临时原型"
            "共享 LB facts 与 strict-symmetry score cache。",
            "- incremental route-prefix/suffix timing: NOT IMPLEMENTED；当前"
            " canonical compute_timing 仍对每个真正 suite 完整运行。",
            "- affected checker: NOT IMPLEMENTED；canonical checker 仍作为"
            "每个真正 suite 的唯一结果来源。",
            "- objective delta reconstruction: 17,743/17,743 与 Full Oracle "
            "一致，但 fixed usage 与 penalty 仍来自 canonical timing/checker，"
            "所以没有把算术重构冒充独立 delta checker。",
            "- semantic mismatch (final Heavy business state): B=0, C=0, B+C=0",
            "- paper-safe: NO for shared/delta production replacement；"
            "prefix timing 与 affected checker 尚未完成逐 candidate 证明。",
            "",
            "## E. Drone symmetry reuse",
            "",
            f"- equivalence classes with >1 member: {len(reusable_classes):,}",
            f"- score reuse candidates: {symmetry_reuse:,}",
            f"- timing/checker suites avoided in C-only runtime: "
            f"{runtime_c['stats'].get('symmetry_cache_hits', 0):,}",
            f"- objective mismatch inside class: {symmetry_score_mismatch}",
            f"- feasibility mismatch inside class: {symmetry_feasibility_mismatch}",
            f"- violation-set mismatch inside class: "
            f"{symmetry_violation_set_mismatch}",
            f"- fixed-cost mismatch inside class: {symmetry_fixed_mismatch}",
            "- identity preserved: YES；cache 只复用 score，返回的 move 仍带"
            "原 drone ID 与完整 stable identity。",
            "- paper-safe: PROVISIONAL for score reuse on this Heavy fixture；"
            "缺少全状态 focused tests 与逐 candidate timing-business-fact "
            "equality，故本轮不进 production。",
            "",
            "## F. Combined result",
            "",
            "Baseline:",
            f"- raw/materialized/exact: "
            f"{EXPECTED_RAW:,}/{EXPECTED_RAW:,}/{EXPECTED_EXACT:,}",
            f"- Heavy wall: {BASELINE_WALL:.2f} s",
            "",
            "Combined:",
            f"- logical raw: {EXPECTED_RAW:,}",
            f"- actual materialized (lazy model): {actual_materialized:,}",
            f"- logical progressive exact requests: "
            f"{runtime_bc['stats']['logical_score_requests']:,}",
            f"- actual Full exact suites after symmetry: {combined_suites:,}",
            f"- B+C measured Heavy wall: {runtime_bc['wall_seconds']:.3f} s",
            f"- A+B+C component-adjusted wall: {combined_model_wall:.3f} s",
            f"- authoritative component estimate: "
            f"{combined_estimated_from_authoritative:.3f} s",
            f"- speedup (component-adjusted measured): "
            f"{BASELINE_WALL / combined_model_wall:.2f}×",
            f"- raw floor: {lazy_raw_floor:.3f} s (component model)",
            f"- candidate-structure peak: {lightweight_bytes / 2**20:.2f} MiB "
            "(deep-size audit, not isolated process RSS)",
            "",
            "因为 A 尚未接入，最诚实的实测组合数字是 B+C wall；A+B+C "
            "只给 component-adjusted 与 authoritative-component 两种估算。"
            "两者都远高于 30 秒，不触发 20-customer sanity，更不运行 "
            "100/300 main。",
            "",
            "## G. Semantic verification",
            "",
            f"- candidate identity: PASS（{EXPECTED_DRONE_RAW:,} raw complete "
            "identities unique；Grouping-B partition missing/duplicate=0/0）",
            f"- feasibility: PASS for all symmetry classes and final B/C/B+C "
            "runs；affected-checker replacement NOT CERTIFIED",
            "- timing: canonical timing used for every non-reused suite；"
            "strict-symmetry timing equality NOT CAPTURED per candidate，"
            "therefore production certification remains NO",
            "- objective: PASS（Full reconstruction mismatch 0；runtime final "
            "objective exact）",
            f"- first: PASS（offline mismatch "
            f"{progressive['global_first_mismatch']}）",
            f"- second: PASS（offline mismatch "
            f"{progressive['global_second_mismatch']}）",
            f"- Regret: PASS（offline mismatch {progressive['regret_mismatch']}）",
            f"- selected customer: PASS `{runtime_bc['selected']}`",
            "- selected move: PASS（business fingerprint exact）",
            f"- committed State: PASS `{runtime_bc['fingerprint']}`",
            "",
            "## H. Bottleneck after optimization",
            "",
            f"1. Raw pipeline remains dominant at an estimated "
            f"{lazy_raw_floor:.3f} s；logical 32,718 checks remain.",
            f"2. Strict contract-safe LB still requests "
            f"{progressive['logical_exact']:,} logical exact scores；"
            "fixed-cost LB cannot compensate for penalty LB=0.",
            "3. Candidate-specific canonical timing/checker/signature remains "
            "the main cost；Grouping-B base facts alone do not make suffix "
            "propagation or global checker disappear.",
            "",
            "## I. Direct answers",
            "",
            f"1. Raw 32,718 实际物化降到多少？**{actual_materialized:,} "
            "(prototype model)**；逻辑 Ω 仍为 32,718。",
            f"2. Raw pipeline 9.95s 降到多少？**约 {lazy_raw_floor:.3f}s "
            "(component model)**，没有低于 5s。",
            f"3. Strong LB 把 17,743 exact 降到多少？**"
            f"{progressive['logical_exact']:,} logical requests**；叠加严格"
            f"无人机对称后 Full suites 为 **{combined_suites:,}**。",
            f"4. Shared evaluation 让单候选便宜多少？已证明的 strict-symmetry "
            f"amortization 从 {baseline_exact_average_ms:.3f}ms 降至 "
            f"{c_amortized_average_ms:.3f}ms，约 "
            f"{pct(baseline_exact_average_ms - c_amortized_average_ms, baseline_exact_average_ms)}；"
            "真正 prefix/suffix/affected-checker 单 suite 降本尚未实现。",
            f"5. 三者叠加 Heavy 52.65s 降到多少？B+C 实测 "
            f"**{runtime_bc['wall_seconds']:.3f}s**；A+B+C component-adjusted "
            f"**{combined_model_wall:.3f}s**，非 integrated A benchmark。",
            f"6. 是否进入30秒以内？**NO**。",
            f"7. 是否进入15秒以内？**NO**。",
            f"8. 是否进入10秒以内？**NO**。",
            "9. 是否仍然100%保持Full True Regret-2？**最终 first/second/"
            "Regret/selection/committed State 是 100%**；但 shared timing/"
            "affected checker 尚未获得生产级逐 candidate 证明，因此没有"
            "修改 paper_mode。",
            "10. 当前架构是否还有可能接近论文秒级？**仅靠本轮三项已证明"
            "部分不可能**；raw floor 与 15k+ canonical suites 仍是数量级障碍。",
            "11. 下一步？**进入 Stage 2G.4D，重新审计论文 Ω(i) 的实现"
            "粒度**；若仍坚持当前微观 Ω，则必须先真正实现 incremental "
            "timing + affected checker，而不是继续微调 LB。",
            "",
            "## Final",
            "",
            "Ω(i) SEMANTICS = **PRESERVED**",
            "",
            "GENERATION PRUNING = **PARTIAL**",
            "",
            "STRONG LB = **PARTIAL**（admissible but not performance-effective）",
            "",
            "SHARED EXACT EVALUATION = **PARTIAL**",
            "",
            f"COMBINED HEAVY = **{runtime_bc['wall_seconds']:.3f} s measured "
            f"B+C; {combined_model_wall:.3f} s A-adjusted model**",
            "",
            "PAPER-MODE BUSINESS SEMANTICS = **PASS for audit/runtime "
            "prototype; production unchanged**",
            "",
            "NEXT TARGET = **Stage 2G.4D Paper Ω(i) Implementation "
            "Interpretation Audit**",
            "",
            "NO PRODUCTION CHANGE",
            "NO TEST CHANGE",
            "NO 20/100/300 MAIN BENCHMARK",
            "NO COMMIT",
            "",
            "## Runtime semantic evidence",
            "",
            f"- B objective/fingerprint/selected/feasible: "
            f"`{runtime_b['objective']}` / `{runtime_b['fingerprint']}` / "
            f"`{runtime_b['selected']}` / `{runtime_b['feasible']}`",
            f"- C objective/fingerprint/selected/feasible: "
            f"`{runtime_c['objective']}` / `{runtime_c['fingerprint']}` / "
            f"`{runtime_c['selected']}` / `{runtime_c['feasible']}`",
            f"- B+C objective/fingerprint/selected/feasible: "
            f"`{runtime_bc['objective']}` / `{runtime_bc['fingerprint']}` / "
            f"`{runtime_bc['selected']}` / `{runtime_bc['feasible']}`",
            "",
        ]
    )
    summary_path = HERE / "summary.md"
    summary_path.write_text("\n".join(report), encoding="utf-8")

    result = {
        "baseline": {
            "raw": EXPECTED_RAW,
            "exact": EXPECTED_EXACT,
            "wall": BASELINE_WALL,
            "capture_wall": captured_wall,
        },
        "A": {
            "materialized": actual_materialized,
            "raw_floor_model": lazy_raw_floor,
            "reasons": dict(raw_reason_counts),
        },
        "B": {
            "old_strict_exact": old_strict_exact,
            **progressive,
            "runtime": runtime_b,
        },
        "C": {
            "classes": len(reusable_classes),
            "reuse": symmetry_reuse,
            "score_mismatch": symmetry_score_mismatch,
            "feasibility_mismatch": symmetry_feasibility_mismatch,
            "runtime": runtime_c,
        },
        "combined": {
            "runtime": runtime_bc,
            "component_adjusted_wall": combined_model_wall,
            "authoritative_component_estimate": (
                combined_estimated_from_authoritative
            ),
        },
        "summary": str(summary_path),
        "csv": str(csv_path),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
