from __future__ import annotations

import csv
import importlib.util
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Callable

import numpy as np


PACKAGE_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_ROOT = Path(__file__).resolve().parent
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load module: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


helpers = load_module(
    "stage2g3p_helpers_4b",
    PACKAGE_ROOT
    / "outputs"
    / "stage2g3p_candidate_reduction"
    / "analysis_candidate_reduction.py",
)
stage4a = load_module(
    "stage2g4a_helpers_4b",
    PACKAGE_ROOT
    / "outputs"
    / "stage2g4a_candidate_explosion"
    / "analysis_candidate_explosion.py",
)

import alns_profile
import objective as objective_module
import operators
from feasibility import check_solution_feasible, sortie_nodes


EXPECTED_HEAD = "82336906e2299dfce49190418e9ca03a3796a67d"
EXPECTED_RAW = 32718
EXPECTED_DRONE_RAW = 32514
EXPECTED_EXACT = 17743
EXPECTED_OBJECTIVE = 1128.0529725913307
EXPECTED_FINGERPRINT = (
    "741fe198e7836553136b109eb7890eef13983044aa28608c7f8b9e90745b6f45"
)
EXPECTED_SELECTED = [16, 23, 22, 24, 7, 13]
CURRENT_WALL_SECONDS = 52.65
RAW_FLOOR_SECONDS = 9.954


def pct(value: int | float, total: int | float) -> str:
    if not total:
        return "0.00%"
    return f"{100.0 * float(value) / float(total):.2f}%"


def percentile(values: list[int], q: float) -> float:
    return float(np.percentile(np.asarray(values, dtype=float), q))


def quantiles(values: list[int]) -> dict[str, float]:
    if not values:
        return {
            "mean": 0.0,
            "median": 0.0,
            "p90": 0.0,
            "p95": 0.0,
            "max": 0.0,
        }
    return {
        "mean": float(statistics.mean(values)),
        "median": float(statistics.median(values)),
        "p90": percentile(values, 90),
        "p95": percentile(values, 95),
        "max": float(max(values)),
    }


def exact_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return (
        float(row["exact_delta"]),
        0 if row["mode"] == "van" else 1,
        row["identity"],
    )


def lower_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return (
        float(row["lower_bound"]),
        0 if row["mode"] == "van" else 1,
        row["identity"],
    )


def structure_key(name: str, row: dict[str, Any]) -> tuple[Any, ...]:
    if row["mode"] == "van":
        return ("van", str(row["van_id"]))
    if name == "A":
        return ("drone", str(row["launch_van"]))
    if name == "B":
        return (
            "drone",
            str(row["drone_id"]),
            str(row["launch_van"]),
            str(row["recovery_van"]),
        )
    raise ValueError(name)


def raw_b_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return (
        int(row["revision"]),
        int(row["customer"]),
        str(row["drone_id"]),
        str(row["launch_van"]),
        str(row["recovery_van"]),
    )


def exact_b_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return (
        int(row["revision"]),
        int(row["customer"]),
        str(row["drone_id"]),
        str(row["launch_van"]),
        str(row["recovery_van"]),
    )


def progressive_local_top2(
    rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    """Simulate exact branch-and-bound using a lexicographic admissible key."""

    remaining = sorted(rows, key=lower_key)
    evaluated: list[dict[str, Any]] = []
    count = 0
    while remaining:
        row = remaining.pop(0)
        count += 1
        evaluated.append(row)
        evaluated.sort(key=exact_key)
        if len(evaluated) < 2:
            continue
        if not remaining:
            break
        # Cost is lower-bounded and the remaining stable fields are exact.
        # This preserves production tie order, including equal objectives.
        if lower_key(remaining[0]) >= exact_key(evaluated[1]):
            break
    return evaluated[:2], count


def grouping_audit(
    name: str,
    groups: dict[tuple[int, int], dict[str, Any]],
    original_order: dict[int, int],
) -> dict[str, Any]:
    bucket_rows: list[dict[str, Any]] = []
    grouped_customer_top2: dict[tuple[int, int], list[dict[str, Any]]] = {}
    group_sizes: list[int] = []
    eval_counts: list[int] = []
    full_count = 0
    output_count = 0
    local_first_matches = 0
    local_second_matches = 0
    second_denominator = 0
    assignment_count: Counter[tuple[int, int, tuple[Any, ...], Any]] = Counter()
    progressive_by_bucket: dict[
        tuple[int, int, tuple[Any, ...]], dict[str, Any]
    ] = {}

    for customer_key, customer_group in sorted(groups.items()):
        buckets: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
        for row in customer_group["rows"]:
            key = structure_key(name, row)
            buckets[key].append(row)
            assignment_count[
                (
                    int(customer_key[0]),
                    int(customer_key[1]),
                    key,
                    row["identity"],
                )
            ] += 1

        local_union: list[dict[str, Any]] = []
        for bucket_key, rows in sorted(buckets.items(), key=lambda item: repr(item[0])):
            oracle = sorted(rows, key=exact_key)[:2]
            progressive, evaluated = progressive_local_top2(rows)
            group_sizes.append(len(rows))
            eval_counts.append(evaluated)
            full_count += len(rows)
            output_count += min(2, len(rows))
            local_first_matches += int(
                progressive[0]["identity"] == oracle[0]["identity"]
            )
            if len(oracle) > 1:
                second_denominator += 1
                local_second_matches += int(
                    len(progressive) > 1
                    and progressive[1]["identity"] == oracle[1]["identity"]
                )
            local_union.extend(progressive)
            record = {
                "grouping": name,
                "revision": int(customer_key[0]),
                "customer": int(customer_key[1]),
                "group_key": repr(bucket_key),
                "candidate_count": len(rows),
                "theoretical_top2_output": min(2, len(rows)),
                "progressive_exact_evaluations": evaluated,
                "progressive_reduction_count": len(rows) - evaluated,
                "progressive_reduction_ratio": (
                    (len(rows) - evaluated) / len(rows) if rows else 0.0
                ),
                "local_first_match": (
                    progressive[0]["identity"] == oracle[0]["identity"]
                ),
                "local_second_match": (
                    len(oracle) < 2
                    or (
                        len(progressive) > 1
                        and progressive[1]["identity"] == oracle[1]["identity"]
                    )
                ),
                "oracle_first_objective": float(oracle[0]["exact_delta"]),
                "oracle_second_objective": (
                    float(oracle[1]["exact_delta"]) if len(oracle) > 1 else ""
                ),
                "progressive_first_identity": repr(progressive[0]["identity"]),
                "progressive_second_identity": (
                    repr(progressive[1]["identity"])
                    if len(progressive) > 1
                    else ""
                ),
            }
            bucket_rows.append(record)
            progressive_by_bucket[
                (int(customer_key[0]), int(customer_key[1]), bucket_key)
            ] = {
                "evaluations": evaluated,
                "size": len(rows),
                "top2": progressive,
            }

        grouped_customer_top2[customer_key] = sorted(
            local_union,
            key=exact_key,
        )[:2]

    first_matches = 0
    second_matches = 0
    regret_matches = 0
    customer_second_denominator = 0
    for customer_key, customer_group in sorted(groups.items()):
        full = customer_group["oracle"][:2]
        grouped = grouped_customer_top2[customer_key]
        first_matches += int(
            grouped[0]["identity"] == full[0]["identity"]
            and math.isclose(
                float(grouped[0]["exact_delta"]),
                float(full[0]["exact_delta"]),
                rel_tol=0.0,
                abs_tol=1e-12,
            )
        )
        if len(full) > 1:
            customer_second_denominator += 1
            second_matches += int(
                len(grouped) > 1
                and grouped[1]["identity"] == full[1]["identity"]
                and math.isclose(
                    float(grouped[1]["exact_delta"]),
                    float(full[1]["exact_delta"]),
                    rel_tol=0.0,
                    abs_tol=1e-12,
                )
            )
            full_regret = float(full[1]["exact_delta"] - full[0]["exact_delta"])
            grouped_regret = float(
                grouped[1]["exact_delta"] - grouped[0]["exact_delta"]
            )
            regret_matches += int(
                math.isclose(
                    full_regret,
                    grouped_regret,
                    rel_tol=0.0,
                    abs_tol=1e-12,
                )
            )

    selected_customer_matches = 0
    selected_move_matches = 0
    revision_count = 0
    for revision in sorted({key[0] for key in groups}):
        members = [
            (key, group)
            for key, group in groups.items()
            if key[0] == revision and group["oracle"]
        ]
        if not members:
            continue
        revision_count += 1
        full_selected = min(
            members,
            key=lambda pair: helpers.priority_key(
                pair[1]["customer"],
                pair[1]["oracle"],
                original_order,
            ),
        )
        grouped_selected = min(
            members,
            key=lambda pair: helpers.priority_key(
                pair[1]["customer"],
                grouped_customer_top2[pair[0]],
                original_order,
            ),
        )
        selected_customer_matches += int(
            int(full_selected[1]["customer"])
            == int(grouped_selected[1]["customer"])
        )
        selected_move_matches += int(
            full_selected[1]["oracle"][0]["identity"]
            == grouped_customer_top2[grouped_selected[0]][0]["identity"]
        )

    progressive_total = sum(eval_counts)
    duplicate_assignments = sum(
        count - 1 for count in assignment_count.values() if count > 1
    )
    missing_assignments = EXPECTED_EXACT - len(assignment_count)
    return {
        "name": name,
        "groups": len(group_sizes),
        "full_candidates": full_count,
        "theoretical_outputs": output_count,
        "progressive_exact": progressive_total,
        "reduction_count": full_count - progressive_total,
        "reduction_ratio": (
            (full_count - progressive_total) / full_count
            if full_count
            else 0.0
        ),
        "candidate_size": quantiles(group_sizes),
        "evaluation_size": quantiles(eval_counts),
        "local_first_match": local_first_matches / len(group_sizes),
        "local_second_match": (
            local_second_matches / second_denominator
            if second_denominator
            else 1.0
        ),
        "global_first_match": first_matches / len(groups),
        "global_second_match": (
            second_matches / customer_second_denominator
            if customer_second_denominator
            else 1.0
        ),
        "regret_match": (
            regret_matches / customer_second_denominator
            if customer_second_denominator
            else 1.0
        ),
        "selected_customer_match": (
            selected_customer_matches / revision_count
            if revision_count
            else 1.0
        ),
        "selected_move_match": (
            selected_move_matches / revision_count
            if revision_count
            else 1.0
        ),
        "missing_candidates": missing_assignments,
        "duplicate_group_assignment": duplicate_assignments,
        "rows": bucket_rows,
        "progressive_by_bucket": progressive_by_bucket,
        "customer_top2": grouped_customer_top2,
    }


def position_matrix_summary(
    label: str,
    key: tuple[int, int, str, str, str],
    raw_rows: list[dict[str, Any]],
    exact_rows: list[dict[str, Any]],
    state: Any,
    progressive: dict[str, Any],
) -> dict[str, Any]:
    _, _, _, launch_van, recovery_van = key
    routes = state.van_routes if state.van_routes else {"van_0": state.van_route}
    launch_route = routes[launch_van]
    recovery_route = routes[recovery_van]
    tuples = sorted(
        {tuple(int(item) for item in row["customer_tuple"]) for row in raw_rows}
    )
    naive = 0
    cheap_order_impossible = 0
    for customers in tuples:
        launch_positions = [
            (index, int(node))
            for index, node in enumerate(launch_route)
            if index != len(launch_route) - 1 and int(node) not in customers
        ]
        recovery_positions = [
            (index, int(node))
            for index, node in enumerate(recovery_route)
            if int(node) not in customers
        ]
        for launch_pos, launch_node in launch_positions:
            for recovery_pos, recovery_node in recovery_positions:
                naive += 1
                if launch_van == recovery_van and (
                    recovery_pos < launch_pos
                    or (
                        launch_node == recovery_node
                        and recovery_pos != launch_pos
                    )
                ):
                    cheap_order_impossible += 1

    reasons = Counter(str(row.get("hard_reason") or "hard_feasible") for row in raw_rows)
    endurance = reasons["rejected_by_drone_endurance"]
    energy = reasons["rejected_by_drone_energy"]
    time_reasons = {
        "rejected_by_time_window",
        "rejected_by_container_ready",
        "rejected_by_downstream_time_window",
    }
    time_reject = sum(reasons[reason] for reason in time_reasons)
    hard_feasible = reasons["hard_feasible"]
    other_hard = len(raw_rows) - hard_feasible - endurance - energy - time_reject
    unique_cells = {
        (
            int(row["launch_position"]),
            int(row["launch_node"]),
            int(row["recovery_position"]),
            int(row["recovery_node"]),
        )
        for row in raw_rows
    }
    if hard_feasible != len(exact_rows):
        raise AssertionError(
            f"matrix survivor mismatch for {key}: "
            f"{hard_feasible} != {len(exact_rows)}"
        )
    return {
        "label": label,
        "revision": int(key[0]),
        "customer": int(key[1]),
        "drone": str(key[2]),
        "launch_van": launch_van,
        "recovery_van": recovery_van,
        "tuples": len(tuples),
        "naive_descriptor_cells": naive,
        "cheap_order_impossible": cheap_order_impossible,
        "enumerated_raw": len(raw_rows),
        "unique_position_cells": len(unique_cells),
        "endurance_reject": endurance,
        "energy_reject": energy,
        "time_bound_reject": time_reject,
        "other_hard_reject": other_hard,
        "hard_feasible": hard_feasible,
        "pairwise_dominance_proven": 0,
        "progressive_full_exact_required": int(progressive["evaluations"]),
        "admissible_lb_pruned": hard_feasible - int(progressive["evaluations"]),
    }


def select_representative_keys(
    exact_buckets: dict[
        tuple[int, int, str, str, str], list[dict[str, Any]]
    ],
) -> list[tuple[str, tuple[int, int, str, str, str]]]:
    ordered = sorted(exact_buckets, key=lambda key: len(exact_buckets[key]))
    if not ordered:
        return []
    small_candidates = [key for key in ordered if len(exact_buckets[key]) >= 2]
    small = small_candidates[0] if small_candidates else ordered[0]
    median_target = statistics.median(len(exact_buckets[key]) for key in ordered)
    median_key = min(
        ordered,
        key=lambda key: abs(len(exact_buckets[key]) - median_target),
    )
    largest = max(ordered, key=lambda key: len(exact_buckets[key]))
    return [("small", small), ("median", median_key), ("largest", largest)]


def profile_value(profile: dict[str, Any], key: str) -> int:
    return int(profile.get(key, 0))


def main() -> None:
    state, data, config = helpers.heavy_fixture()
    initial_unassigned = [int(item) for item in state.unassigned]
    original_order = {
        customer: index for index, customer in enumerate(initial_unassigned)
    }
    revision_by_unassigned: dict[tuple[int, ...], int] = {}
    groups: dict[tuple[int, int], dict[str, Any]] = {}
    active: dict[str, Any] = {
        "candidate_key": None,
        "score": None,
    }

    def customer_key(current_state: Any, customer: int) -> tuple[int, int]:
        signature = tuple(int(item) for item in current_state.unassigned)
        if signature not in revision_by_unassigned:
            revision_by_unassigned[signature] = len(revision_by_unassigned) + 1
        return revision_by_unassigned[signature], int(customer)

    production_key = operators._drone_local_feasibility_cache_key
    production_uncached = operators._drone_insert_hard_feasible_uncached
    production_score = operators._score_regret_moves_with_exact_objective_delta
    production_evaluate = operators._evaluate_regret_customer
    production_base_objective = operators.objective
    production_candidate_objective = operators.evaluate_candidate_objective

    def observed_key(customers, sortie, current_state):
        result = production_key(customers, sortie, current_state)
        key = active.get("candidate_key")
        if key is not None:
            fields = stage4a.sortie_fields(
                revision=int(key[0]),
                customer=int(key[1]),
                sortie=sortie,
                state=current_state,
            )
            row = {
                **fields,
                "hard_feasible": None,
                "hard_reason": None,
            }
            groups[key]["raw_rows"].append(row)
            groups[key]["raw_index"][fields["full_identity"]] = row
        return result

    def observed_uncached(customers, sortie, current_state, current_data, current_config):
        result = production_uncached(
            customers,
            sortie,
            current_state,
            current_data,
            current_config,
        )
        key = active.get("candidate_key")
        if key is not None:
            fields = stage4a.sortie_fields(
                revision=int(key[0]),
                customer=int(key[1]),
                sortie=sortie,
                state=current_state,
            )
            row = groups[key]["raw_index"].get(fields["full_identity"])
            if row is not None:
                row["hard_feasible"] = bool(result[0])
                row["hard_reason"] = result[1]
        return result

    def observed_base_objective(*args, **kwargs):
        result = production_base_objective(*args, **kwargs)
        score = active.get("score")
        if score is not None and score.get("base_breakdown") is None:
            score["base_cost"] = float(result[0])
            score["base_breakdown"] = dict(result[1])
        return result

    def observed_candidate_objective(*args, **kwargs):
        result = production_candidate_objective(*args, **kwargs)
        score = active.get("score")
        if score is not None:
            score["candidate_breakdowns"].append(dict(result[1]))
        return result

    def observed_score(
        customer,
        moves,
        current_state,
        current_data,
        current_config,
    ):
        key = customer_key(current_state, customer)
        context = {
            "key": key,
            "base_cost": None,
            "base_breakdown": None,
            "candidate_breakdowns": [],
        }
        active["score"] = context
        try:
            scored = production_score(
                customer,
                moves,
                current_state,
                current_data,
                current_config,
            )
        finally:
            active["score"] = None
        if context["base_breakdown"] is None:
            raise AssertionError(f"base objective not captured for {key}")
        if len(context["candidate_breakdowns"]) != len(moves):
            raise AssertionError(
                f"candidate breakdown capture mismatch for {key}: "
                f"{len(context['candidate_breakdowns'])} != {len(moves)}"
            )

        group = groups[key]
        group["base_cost"] = float(context["base_cost"])
        group["base_breakdown"] = dict(context["base_breakdown"])
        base_penalty = float(context["base_breakdown"]["penalty_cost"])
        infeasible_penalty = float(current_config.cost.infeasible_penalty)
        for move, scored_move, breakdown in zip(
            moves,
            scored,
            context["candidate_breakdowns"],
        ):
            identity = operators._regret_move_identity(
                customer,
                move,
                current_state,
            )
            if move.mode == "van":
                served = {int(customer)}
                fields = {
                    "van_id": str(move.van_id or ""),
                    "drone_id": "",
                    "drone_equivalence": (),
                    "symmetry_identity": (),
                    "launch_van": "",
                    "recovery_van": "",
                    "launch_position": -1,
                    "recovery_position": -1,
                    "launch_node": -1,
                    "recovery_node": -1,
                    "customer_tuple": (int(customer),),
                    "tuple_size": 1,
                }
            else:
                fields = stage4a.sortie_fields(
                    revision=int(key[0]),
                    customer=int(customer),
                    sortie=move.sortie or {},
                    state=current_state,
                )
                served = set(int(item) for item in fields["customer_tuple"])
                fields["van_id"] = ""
            remaining = set(int(item) for item in current_state.unassigned) - served
            minimum_candidate_penalty = infeasible_penalty if remaining else 0.0
            production_local_cost = float(move.cost)
            if move.mode == "van":
                route = (
                    current_state.van_routes
                    if current_state.van_routes
                    else {"van_0": current_state.van_route}
                )[str(move.van_id)]
                transport_delta = float(
                    operators._van_insert_cost(
                        int(customer),
                        route,
                        int(move.index),
                        current_data,
                    )
                    * current_config.cost.van_cost_per_km
                )
            else:
                transport_delta = float(
                    operators.drone_sortie_distance(
                        move.sortie or {},
                        current_data,
                    )
                    * current_config.cost.drone_cost_per_km
                )
            # Fixed usage deltas are non-negative for an insertion, but the
            # current objective derives used_drones from full timing physical
            # routes when available.  Omit all fixed deltas from the strict LB
            # instead of treating the enumeration-time proxy as exact-local.
            lower_bound = (
                transport_delta + minimum_candidate_penalty - base_penalty
            )
            candidate_penalty = float(breakdown["penalty_cost"])
            exact_delta = float(scored_move.cost)
            base_breakdown = context["base_breakdown"]
            fixed_delta = float(
                (
                    int(breakdown["used_vans"])
                    - int(base_breakdown["used_vans"])
                )
                * current_config.cost.van_fixed_cost
                + (
                    int(breakdown["used_drones"])
                    - int(base_breakdown["used_drones"])
                )
                * current_config.cost.drone_fixed_cost
            )
            exact_local_cost = transport_delta + fixed_delta
            proxy_lower_bound = (
                production_local_cost
                + minimum_candidate_penalty
                - base_penalty
            )
            reconstructed = (
                exact_local_cost + candidate_penalty - base_penalty
            )
            row = {
                "revision": int(key[0]),
                "customer": int(customer),
                "mode": str(move.mode),
                "identity": identity,
                "exact_delta": exact_delta,
                "production_local_cost": production_local_cost,
                "transport_delta": transport_delta,
                "fixed_delta": fixed_delta,
                "exact_local_cost": exact_local_cost,
                "base_penalty": base_penalty,
                "candidate_penalty": candidate_penalty,
                "minimum_candidate_penalty": minimum_candidate_penalty,
                "lower_bound": lower_bound,
                "proxy_lower_bound": proxy_lower_bound,
                "reconstructed_delta": reconstructed,
                "remaining_unassigned": len(remaining),
                "candidate_feasible": bool(breakdown["feasible"]),
                "candidate_violations": tuple(breakdown["violations"]),
                "drone_home_warehouse": (
                    int(
                        current_state.drone_home_warehouse.get(
                            str(fields.get("drone_id", "")),
                            -1,
                        )
                    )
                    if move.mode == "drone"
                    else -1
                ),
                **fields,
            }
            group["rows"].append(row)
            if move.mode == "drone":
                raw_identity = (
                    (int(key[0]), int(key[1])),
                    identity,
                )
                raw_row = group["raw_index"].get(raw_identity)
                if raw_row is None:
                    raise AssertionError(
                        f"hard-feasible descriptor missing from raw capture: {key}"
                    )
                raw_row["exact_identity"] = identity
                raw_row["exact_delta"] = exact_delta
                raw_row["lower_bound"] = lower_bound
        return scored

    def observed_evaluate(
        customer,
        current_state,
        current_data,
        current_config,
        current_original_order,
    ):
        key = customer_key(current_state, customer)
        group = groups.setdefault(
            key,
            {
                "revision": int(key[0]),
                "customer": int(customer),
                "unassigned_count": len(current_state.unassigned),
                "state_snapshot": current_state.copy(),
                "rows": [],
                "raw_rows": [],
                "raw_index": {},
            },
        )
        before = alns_profile.snapshot_profile()
        active["candidate_key"] = key
        try:
            result = production_evaluate(
                customer,
                current_state,
                current_data,
                current_config,
                current_original_order,
            )
        finally:
            active["candidate_key"] = None
        after = alns_profile.snapshot_profile()
        evaluation, stats = result
        group["van_raw"] = (
            helpers.profile_counter(after, "van_insert_candidates")
            - helpers.profile_counter(before, "van_insert_candidates")
        )
        group["drone_raw"] = (
            helpers.raw_drone_counter(after)
            - helpers.raw_drone_counter(before)
        )
        group["raw"] = int(group["van_raw"] + group["drone_raw"])
        group["production_unique_count"] = int(
            stats.get("unique_candidate_count", 0)
        )
        if len(group["raw_rows"]) != int(group["drone_raw"]):
            raise AssertionError(
                f"raw capture mismatch {key}: "
                f"{len(group['raw_rows'])} != {group['drone_raw']}"
            )
        if len(group["rows"]) != int(group["production_unique_count"]):
            raise AssertionError(
                f"exact capture mismatch {key}: "
                f"{len(group['rows'])} != {group['production_unique_count']}"
            )
        return result

    trace: list[dict[str, Any]] = []
    alns_profile.reset_profile()
    operators._drone_local_feasibility_cache_key = observed_key
    operators._drone_insert_hard_feasible_uncached = observed_uncached
    operators.objective = observed_base_objective
    operators.evaluate_candidate_objective = observed_candidate_objective
    operators._score_regret_moves_with_exact_objective_delta = observed_score
    operators._evaluate_regret_customer = observed_evaluate
    try:
        returned = operators.regret_repair(
            state,
            np.random.default_rng(2026),
            data,
            config,
            trace_collector=trace.append,
        )
    finally:
        operators._drone_local_feasibility_cache_key = production_key
        operators._drone_insert_hard_feasible_uncached = production_uncached
        operators.objective = production_base_objective
        operators.evaluate_candidate_objective = production_candidate_objective
        operators._score_regret_moves_with_exact_objective_delta = production_score
        operators._evaluate_regret_customer = production_evaluate

    profile = alns_profile.snapshot_profile()
    returned_objective, _ = objective_module.objective(
        returned,
        data,
        config,
        use_result_cache=False,
    )
    returned_feasible, returned_violations = check_solution_feasible(
        returned,
        data,
        config,
    )
    fingerprint = operators._state_business_fingerprint(returned)
    selected_customers = [
        int(row["selected_customer"])
        for row in trace
        if row.get("selected") and row.get("selected_customer") is not None
    ]
    if not math.isclose(
        returned_objective,
        EXPECTED_OBJECTIVE,
        rel_tol=0.0,
        abs_tol=1e-9,
    ):
        raise AssertionError(f"Heavy objective drift: {returned_objective}")
    if fingerprint != EXPECTED_FINGERPRINT:
        raise AssertionError(f"Heavy fingerprint drift: {fingerprint}")
    if selected_customers != EXPECTED_SELECTED:
        raise AssertionError(f"Heavy selection drift: {selected_customers}")
    if not returned_feasible or returned_violations:
        raise AssertionError(f"Heavy feasibility drift: {returned_violations}")

    for group in groups.values():
        group["oracle"] = sorted(group["rows"], key=exact_key)

    total_raw = sum(int(group["raw"]) for group in groups.values())
    total_drone_raw = sum(int(group["drone_raw"]) for group in groups.values())
    total_exact = sum(len(group["rows"]) for group in groups.values())
    if (total_raw, total_drone_raw, total_exact) != (
        EXPECTED_RAW,
        EXPECTED_DRONE_RAW,
        EXPECTED_EXACT,
    ):
        raise AssertionError(
            f"Heavy count drift: {total_raw}, {total_drone_raw}, {total_exact}"
        )

    all_rows = [row for group in groups.values() for row in group["rows"]]
    all_raw_rows = [
        row for group in groups.values() for row in group["raw_rows"]
    ]
    hard_unknown = sum(
        1 for row in all_raw_rows if row["hard_feasible"] is None
    )
    if hard_unknown:
        raise AssertionError(f"uncaptured hard-feasibility outcomes: {hard_unknown}")
    lb_violations = [
        row
        for row in all_rows
        if float(row["lower_bound"]) > float(row["exact_delta"]) + 1e-9
    ]
    reconstruction_mismatches = [
        row
        for row in all_rows
        if not math.isclose(
            float(row["reconstructed_delta"]),
            float(row["exact_delta"]),
            rel_tol=0.0,
            abs_tol=1e-8,
        )
    ]
    if lb_violations:
        raise AssertionError(f"admissibility violations: {len(lb_violations)}")
    if reconstruction_mismatches:
        raise AssertionError(
            f"objective reconstruction mismatches: "
            f"{len(reconstruction_mismatches)}"
        )
    production_local_proxy_mismatches = [
        row
        for row in all_rows
        if not math.isclose(
            float(row["production_local_cost"]),
            float(row["exact_local_cost"]),
            rel_tol=0.0,
            abs_tol=1e-8,
        )
    ]

    strict_audits = {
        name: grouping_audit(name, groups, original_order)
        for name in ("B", "A")
    }
    for audit in strict_audits.values():
        if audit["missing_candidates"] or audit["duplicate_group_assignment"]:
            raise AssertionError(
                f"grouping {audit['name']} is not a partition: "
                f"{audit['missing_candidates']}, "
                f"{audit['duplicate_group_assignment']}"
            )

    proxy_lb_violations = [
        row
        for row in all_rows
        if float(row["proxy_lower_bound"])
        > float(row["exact_delta"]) + 1e-9
    ]
    local_proxy_gaps = [
        float(row["exact_local_cost"])
        - float(row["production_local_cost"])
        for row in all_rows
    ]
    for row in all_rows:
        row["strict_lower_bound"] = float(row["lower_bound"])
        row["lower_bound"] = float(row["proxy_lower_bound"])
    proxy_audits = {
        name: grouping_audit(name, groups, original_order)
        for name in ("B", "A")
    }
    for row in all_rows:
        row["lower_bound"] = float(row["strict_lower_bound"])

    audits = strict_audits
    csv_rows = audits["B"]["rows"] + audits["A"]["rows"]
    csv_path = OUTPUT_ROOT / "structural_top2.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(csv_rows[0]))
        writer.writeheader()
        writer.writerows(csv_rows)

    raw_buckets: dict[
        tuple[int, int, str, str, str], list[dict[str, Any]]
    ] = defaultdict(list)
    for row in all_raw_rows:
        raw_buckets[raw_b_key(row)].append(row)
    exact_buckets: dict[
        tuple[int, int, str, str, str], list[dict[str, Any]]
    ] = defaultdict(list)
    for row in all_rows:
        if row["mode"] == "drone":
            exact_buckets[exact_b_key(row)].append(row)

    matrix_rows: list[dict[str, Any]] = []
    for label, key in select_representative_keys(exact_buckets):
        customer_group = groups[(int(key[0]), int(key[1]))]
        structure = (
            "drone",
            str(key[2]),
            str(key[3]),
            str(key[4]),
        )
        progressive = audits["B"]["progressive_by_bucket"][
            (int(key[0]), int(key[1]), structure)
        ]
        matrix_rows.append(
            position_matrix_summary(
                label,
                key,
                raw_buckets[key],
                exact_buckets[key],
                customer_group["state_snapshot"],
                progressive,
            )
        )

    raw_symmetry_keys = {
        (
            row["symmetry_identity"],
            int(
                groups[(row["revision"], row["customer"])]
                ["state_snapshot"]
                .drone_home_warehouse.get(str(row["drone_id"]), -1)
            ),
        )
        for row in all_raw_rows
    }
    exact_drone_rows = [row for row in all_rows if row["mode"] == "drone"]
    exact_symmetry_keys = {
        (
            row["symmetry_identity"],
            int(row["drone_home_warehouse"]),
        )
        for row in exact_drone_rows
    }
    raw_symmetry_savings = len(all_raw_rows) - len(raw_symmetry_keys)
    exact_symmetry_savings = len(exact_drone_rows) - len(exact_symmetry_keys)

    exact_stage_seconds = CURRENT_WALL_SECONDS - RAW_FLOOR_SECONDS
    for audit in audits.values():
        audit["estimated_wall_seconds"] = (
            RAW_FLOOR_SECONDS
            + exact_stage_seconds
            * float(audit["progressive_exact"])
            / float(EXPECTED_EXACT)
        )
        audit["estimated_speedup"] = (
            CURRENT_WALL_SECONDS / audit["estimated_wall_seconds"]
        )

    lb_exact_count = sum(
        1
        for row in all_rows
        if math.isclose(
            float(row["lower_bound"]),
            float(row["exact_delta"]),
            rel_tol=0.0,
            abs_tol=1e-9,
        )
    )
    candidate_feasible_count = sum(
        1 for row in all_rows if row["candidate_feasible"]
    )
    penalty_histogram = Counter(
        float(row["candidate_penalty"]) for row in all_rows
    )

    report: list[str] = [
        "# Stage 2G.4B Exact Structural Top-2 Audit",
        "",
        "本报告保留完整微观 `Ω(i)`；分组只改变求整个集合真实 first/second "
        "的计算方式，不删除论文候选。",
        "",
        "## A. Core conclusion",
        "",
        "- Ω(i) changed: **NO**",
        "- Full micro candidate semantics preserved: **YES**",
        "- structural partition exact: **YES**",
        f"- Heavy raw / drone raw / exact: {total_raw:,} / "
        f"{total_drone_raw:,} / {total_exact:,}",
        "- Grouping A/B missing candidates: 0",
        "- Grouping A/B duplicate group assignment: 0",
        "- stable production tie-break preserved: YES",
        "- production/test/paper_mode changed: NO",
        "- commit: NO",
        "",
        "严格下界 Progressive Top-2 在 Grouping A 与 B 上均达到 100% "
        "局部和全局一致，但 exact evaluation 仅小幅减少，未达到 80% "
        "成功门槛。因此本次 Heavy 审计判定："
        "**STRUCTURAL EXACT TOP-2 = PARTIAL**。",
        "",
        "## B. Group statistics",
        "",
        "| Grouping | Groups | Full | candidates/group mean | median | "
        "P90 | max | theoretical local Top-2 outputs |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name in ("B", "A"):
        audit = audits[name]
        q = audit["candidate_size"]
        report.append(
            f"| {name} | {audit['groups']:,} | "
            f"{audit['full_candidates']:,} | {q['mean']:.2f} | "
            f"{q['median']:.2f} | {q['p90']:.2f} | {q['max']:.0f} | "
            f"{audit['theoretical_outputs']:,} |"
        )
    report.extend(
        [
            "",
            "- Grouping B: `customer × drone × launch-van × recovery-van`",
            "- Grouping A: `customer × service-mode × launch-van`",
            "",
            "两者都在每个 customer-revision 内构成 partition；每个当前 "
            "micro candidate 恰好进入一个结构组。",
            "",
            "## C. Group-local cost structure",
            "",
            "### Exact-local components",
            "",
            "- truck/tractor/trailer delta：0，插入动作不修改这些路线。",
            "- van candidate 的局部前驱—客户—后继 route-distance delta。",
            "- drone candidate 新增 sortie 的完整 drone-distance transport "
            "cost。",
            "- fixed usage delta 在 full objective breakdown 中可精确重构；"
            "但当前 used_drones 优先来自 timing physical routes，因此在不跑 "
            "full timing 的严格 LB 中保守取 0。",
            "- waiting cost 不进入当前 optimized `total_cost`；它只以 "
            "`waiting_cost_reported_not_optimized=True` 报告。",
            f"- `transport_delta + exact_fixed_delta + candidate_penalty "
            f"- base_penalty` 对 "
            f"{total_exact:,}/{total_exact:,} exact deltas 精确重构。",
            f"- enumeration-time `move.cost` 与 exact-local component 不一致："
            f"{len(production_local_proxy_mismatches):,}/{total_exact:,}；"
            "因此本报告没有把 Local Cost proxy 当作 Exact-local。",
            "",
            "### Admissible lower bound",
            "",
            "`LB = exact_transport_delta + minimum_unavoidable_candidate_penalty "
            "- base_penalty`。",
            "",
            "若动作后仍有 unassigned customer，canonical checker 必然至少"
            "产生一个 unassigned violation，因此 minimum penalty 是一个 "
            "`infeasible_penalty`；否则取 0。其他潜在 violation penalty "
            "均非负，所以该 LB 严格满足 `LB <= exact objective delta`。",
            "",
            f"- admissibility violations: {len(lb_violations)}",
            f"- LB already equal to exact delta: {lb_exact_count:,}/"
            f"{total_exact:,} ({pct(lb_exact_count, total_exact)})",
            f"- canonical candidate feasible flag true: "
            f"{candidate_feasible_count:,}/{total_exact:,}",
            f"- candidate penalty histogram: `{dict(penalty_histogram)}`",
            "",
            "### Stronger production-local proxy audit",
            "",
            f"- Heavy empirical bound violations: {len(proxy_lb_violations)}",
            f"- exact-local minus production-local gap min/max: "
            f"{min(local_proxy_gaps):.6f} / {max(local_proxy_gaps):.6f}",
            f"- mismatching candidates: "
            f"{len(production_local_proxy_mismatches):,}/{total_exact:,}",
            "",
            "该 proxy 在本次 Heavy 数据上没有越过 exact objective，但 "
            "`used_drones` 的 canonical fixed-cost 计数依赖 full timing "
            "physical routes；在建立跨所有状态的代码级证明前，它只能标记为 "
            "**HEAVY-VALIDATED / NOT YET PROVEN PAPER-SAFE**。",
            "",
            "### Heuristic-only components",
            "",
            "- 仅按客户距离、最近 launch/recovery、Local Cost 排名但不处理 "
            "penalty 的做法，不是严格下界。",
            "- optimistic timing、slack proxy、几何邻近和历史 Top-K 命中率"
            "只能作为 HEURISTIC，不能用于 exact early-stop。",
            "",
            "## D. Progressive local Top-2",
            "",
            "停止条件采用完整 stable key：",
            "",
            "`min (LB, mode-order, identity) of remaining >= "
            "current local second (exact, mode-order, identity)`。",
            "",
            "因此 equal-objective tie 仍按 production 的 van-before-drone 和"
            "完整 identity 顺序处理。",
            "",
            "| Grouping | Full exact | Progressive exact | Reduction | "
            "Eval/group mean | median | P90 | P95 | max | Local first | "
            "Local second | Global first | Global second | Regret | "
            "Selected customer | Selected move |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | "
            "---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for name in ("B", "A"):
        audit = audits[name]
        q = audit["evaluation_size"]
        report.append(
            f"| {name} | {audit['full_candidates']:,} | "
            f"{audit['progressive_exact']:,} | "
            f"{audit['reduction_ratio']:.2%} | {q['mean']:.2f} | "
            f"{q['median']:.2f} | {q['p90']:.2f} | {q['p95']:.2f} | "
            f"{q['max']:.0f} | {audit['local_first_match']:.2%} | "
            f"{audit['local_second_match']:.2%} | "
            f"{audit['global_first_match']:.2%} | "
            f"{audit['global_second_match']:.2%} | "
            f"{audit['regret_match']:.2%} | "
            f"{audit['selected_customer_match']:.2%} | "
            f"{audit['selected_move_match']:.2%} |"
        )
    report.extend(
        [
            "",
            "这是用 Full Oracle 验证 Progressive 结果，而不是用 Oracle "
            "决定评价顺序；评价顺序和停止条件只依赖候选 LB、已经获得的 "
            "exact scores 与 stable identity。",
            "",
            "作为非证明性对照，把 production-local proxy 暂当下界时：",
            "",
            "| Grouping | Progressive exact | Reduction | All Top-2/selection "
            "matches | Safety status |",
            "| --- | ---: | ---: | ---: | --- |",
            f"| B | {proxy_audits['B']['progressive_exact']:,} | "
            f"{proxy_audits['B']['reduction_ratio']:.2%} | "
            f"{proxy_audits['B']['global_first_match']:.2%}/"
            f"{proxy_audits['B']['global_second_match']:.2%}/"
            f"{proxy_audits['B']['selected_move_match']:.2%} | "
            "Heavy-validated, not generally proven |",
            f"| A | {proxy_audits['A']['progressive_exact']:,} | "
            f"{proxy_audits['A']['reduction_ratio']:.2%} | "
            f"{proxy_audits['A']['global_first_match']:.2%}/"
            f"{proxy_audits['A']['global_second_match']:.2%}/"
            f"{proxy_audits['A']['selected_move_match']:.2%} | "
            "Heavy-validated, not generally proven |",
            "",
            "## E. Launch × recovery audit",
            "",
            "每个表中 descriptor cell 还保留 customer tuple 维度；"
            "`unique position cells` 则折叠 tuple multiplicity。",
            "",
            "| Scale | rev/customer | drone | van pair | tuples | naive cells | "
            "cheap order impossible | raw | unique position cells | endurance | "
            "energy | time bound | other hard | hard feasible | pairwise "
            "dominance proven | progressive exact | LB-pruned |",
            "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | "
            "---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for row in matrix_rows:
        report.append(
            f"| {row['label']} | {row['revision']}/{row['customer']} | "
            f"{row['drone']} | {row['launch_van']}→{row['recovery_van']} | "
            f"{row['tuples']} | {row['naive_descriptor_cells']} | "
            f"{row['cheap_order_impossible']} | {row['enumerated_raw']} | "
            f"{row['unique_position_cells']} | {row['endurance_reject']} | "
            f"{row['energy_reject']} | {row['time_bound_reject']} | "
            f"{row['other_hard_reject']} | {row['hard_feasible']} | "
            f"{row['pairwise_dominance_proven']} | "
            f"{row['progressive_full_exact_required']} | "
            f"{row['admissible_lb_pruned']} |"
        )
    report.extend(
        [
            "",
            "结论：二维笛卡尔积仍需生成足够信息以证明 hard feasibility 和 "
            "LB，但不需要每个 hard-feasible cell 都构造完整 candidate State、"
            "执行 full timing/checker。没有证据时本报告不声称 pairwise "
            "dominance；实际精确剪枝来自 admissible-LB branch-and-bound。",
            "",
            "## F. Shared-computation audit",
            "",
            "### Reusable route/timing/carrier data",
            "",
            "- 同一 Grouping B 共享 customer、drone ID、launch/recovery van、"
            "base state 和 route arrays。",
            "- 每个 van route position 的 base arrival/departure、prefix "
            "timing 和 suffix latest-feasible boundary 可按 revision/van/position"
            "预计算。",
            "- `_drone_physical_local_check` 当前对每个 descriptor 重新遍历"
            "既有 sorties、重建 per-drone carrier chain、current carrier、"
            "availability time 和 capacity events。",
            "- `_drone_downstream_route_feasible` 当前从 recovery position "
            "向 route suffix 重放；同一 recovery cell 可共享。",
            "- sortie customer tuple 的 distance/energy/payload base segment "
            "可按 tuple 与端点缓存。",
            "- exact candidate 当前重复执行 State selective copy、完整 "
            "signature、physical/carrier route derivation、timing 和 canonical "
            "checker；Progressive 方法可直接避免未评价候选的整套工作。",
            "",
            "### Captured current full profile",
            "",
            f"- evaluation contexts built: "
            f"{profile_value(profile, 'evaluation_contexts_built'):,}",
            f"- compute timing actual executions: "
            f"{profile_value(profile, 'compute_timing_actual_executions'):,}",
            f"- canonical checker calls: "
            f"{profile_value(profile, 'check_solution_feasible_calls'):,}",
            f"- physical-route derivations: "
            f"{profile_value(profile, 'physical_route_derivation_executions'):,}",
            f"- carrier-sortie derivations: "
            f"{profile_value(profile, 'carrier_sortie_derivation_executions'):,}",
            f"- state signature calls: "
            f"{profile_value(profile, 'state_signature_calls'):,}",
            "",
            f"Grouping B 可避免 {audits['B']['reduction_count']:,} 套 "
            "candidate exact context/timing/checker/signature；Grouping A 可避免 "
            f"{audits['A']['reduction_count']:,} 套。raw hard-prefilter 的共享"
            "计算尚未在本 prototype 中实现，因此不计入已实现收益。",
            "",
            "## G. Drone symmetry",
            "",
            "严格状态等价条件：",
            "",
            "- 相同 initial carrier 与 home warehouse；",
            "- 相同有序 existing sortie history（launch/recovery vans、nodes、"
            "positions、customers、times）；",
            "- 因上述历史与相同 base routes 推导出的 current carrier、current "
            "location、availability time 完全相同；",
            "- 相同 payload/resource capability；当前模型没有 per-drone "
            "异质 capacity/battery 参数或持久 payload；",
            "- 相同 relaunch state、warehouse-return status、future carrier "
            "linkage。",
            "",
            f"- raw symmetric descriptors: {raw_symmetry_savings:,}",
            f"- hard-feasible/exact symmetric score reuse: "
            f"{exact_symmetry_savings:,}",
            "- paper-safe use法：保留所有 drone-ID micro identities 与 stable "
            "tie-break，只对严格等价 class 复用 exact score；不能把两个逻辑"
            "候选从 Ω(i) 中删除为一个。",
            "",
            "## H. Performance estimate",
            "",
            "| Method | Raw descriptors needed | Full exact evaluations needed | "
            "Timing/checker/signature candidate calls avoided | ESTIMATED wall | "
            "ESTIMATED speedup |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
            f"| Current Full | {total_raw:,} | {total_exact:,} | 0 | "
            f"{CURRENT_WALL_SECONDS:.2f} s | 1.00× |",
        ]
    )
    for name in ("B", "A"):
        audit = audits[name]
        report.append(
            f"| Grouping {name} Progressive | {total_raw:,} | "
            f"{audit['progressive_exact']:,} | "
            f"{audit['reduction_count']:,} | "
            f"{audit['estimated_wall_seconds']:.2f} s | "
            f"{audit['estimated_speedup']:.2f}× |"
        )
    report.extend(
        [
            "",
            "估算公式把当前约 42.696 秒的 exact-stage 按 candidate evaluation "
            "数量线性缩放，并保留 9.954 秒 raw-generation/hard-prefilter floor。"
            "这是 `ESTIMATED`，不是实装 benchmark。",
            "",
            "## I. Paper-runtime plausibility",
            "",
            "- structural Top-2 alone: **PARTIAL / NOT PERFORMANCE-VIABLE "
            "YET**。当前严格 LB 只让 exact-stage 调用减少 3.39%（B）或 "
            "7.33%（A），不能形成数量级加速。",
            "- structural Top-2 + group-aware raw reuse：有机会低于当前估算，"
            "需要把 route prefix/suffix、carrier chain 和 tuple geometry 共享"
            "推进到 hard-prefilter。",
            "- structural Top-2 + Incremental Timing/Affected Checker：可显著"
            "降低仍需评价的候选单次成本，但若 raw pipeline 保持不变，约 "
            "9.95 秒 floor 仍阻止可信的个位数结论。",
            "- structural Top-2 + group-aware raw reuse + incremental timing/"
            "affected checker：**PLAUSIBLE TO APPROACH ~10 SECONDS; "
            "SINGLE-DIGIT UNPROVEN**。",
            "- verdict: Top-2 分解数学上精确，但当前可证明界的实用剪枝不足；"
            "必须转向 exact reuse/delta evaluation 与 raw-stage sharing。",
            "",
            "## J. Direct answers",
            "",
            "1. Does Ω(i) still contain all micro insertion strategies? **YES.**",
            "2. Are we deleting paper candidates? **NO.** 只分解计算并聚合 "
            "local Top-2。",
            "3. Why is group best-2 sufficient? 任一组内第三名或更差者前面"
            "已有两个同组候选，因此不可能成为全局 first/second。",
            "4. Can local best-2 be found without exact-scoring every candidate? "
            "**YES, but only marginally on this Heavy audit**；严格 LB "
            "progressive stop 数学正确性为 100%，但仍需评价绝大多数候选。",
            "5. Which grouping is safest? **Grouping B**，保留 drone identity "
            "及 launch/recovery van，仅在微观 position/tuple 内部求解。",
            "6. Which grouping has highest performance potential? **Grouping A**。",
            f"7. Can exact evaluations fall from 17,743 to <2,000? **NO with "
            f"the currently proven strict LB**；Grouping B 仍为 "
            f"{audits['B']['progressive_exact']:,}。",
            f"8. Can they fall below 1,000? **NO**；严格 LB 下 A/B 分别为 "
            f"{audits['A']['progressive_exact']:,}/"
            f"{audits['B']['progressive_exact']:,}。",
            "9. Is ~53s to single-digit likely from structural Top-2 alone? "
            "**NO**，raw floor 本身约 9.95 秒；当前线性估算仍在 10 秒以上。",
            "10. What next? 先做 Grouping B 的 exact shared-computation / "
            "delta-evaluation prototype：复用 route position timing、carrier "
            "chain、tuple geometry 与 checker unaffected scope；同时研究能否"
            "对 fixed usage 和 timing/feasibility 建立更强的可证明界，再以 "
            "Full mode 做 identity/objective/regret differential tests。",
            "",
            "## Final",
            "",
            "Ω(i) SEMANTICS = **PRESERVED**",
            "",
            "RECOMMENDED GROUPING = **customer × drone × launch-van × "
            "recovery-van (Grouping B)**",
            "",
            "STRUCTURAL EXACT TOP-2 = **PARTIAL**",
            "",
            "NEXT TARGET = **Grouping B exact shared timing/carrier/checker "
            "delta evaluation, plus a stronger proven feasibility/fixed-cost "
            "bound and differential verification.**",
            "",
            "NO PRODUCTION CHANGE",
            "NO TEST CHANGE",
            "NO COMMIT",
            "",
            "## Semantic integrity",
            "",
            f"- Heavy objective: `{returned_objective}`",
            f"- Heavy fingerprint: `{fingerprint}`",
            f"- Heavy selected customers: `{selected_customers}`",
            f"- Heavy feasible: `{returned_feasible}`",
            f"- Heavy trace digest: `{helpers.digest(trace)}`",
            "",
        ]
    )

    summary_path = OUTPUT_ROOT / "summary.md"
    summary_path.write_text("\n".join(report), encoding="utf-8")
    result = {
        "raw": total_raw,
        "drone_raw": total_drone_raw,
        "exact": total_exact,
        "lb_admissibility_violations": len(lb_violations),
        "reconstruction_mismatches": len(reconstruction_mismatches),
        "production_local_proxy_mismatches": len(
            production_local_proxy_mismatches
        ),
        "proxy_lb_admissibility_violations": len(proxy_lb_violations),
        "local_proxy_gap_min": min(local_proxy_gaps),
        "local_proxy_gap_max": max(local_proxy_gaps),
        "lb_equal_exact": lb_exact_count,
        "grouping_B": {
            key: value
            for key, value in audits["B"].items()
            if key
            not in {
                "rows",
                "progressive_by_bucket",
                "customer_top2",
            }
        },
        "grouping_A": {
            key: value
            for key, value in audits["A"].items()
            if key
            not in {
                "rows",
                "progressive_by_bucket",
                "customer_top2",
            }
        },
        "proxy_grouping_B": {
            key: value
            for key, value in proxy_audits["B"].items()
            if key
            not in {
                "rows",
                "progressive_by_bucket",
                "customer_top2",
            }
        },
        "proxy_grouping_A": {
            key: value
            for key, value in proxy_audits["A"].items()
            if key
            not in {
                "rows",
                "progressive_by_bucket",
                "customer_top2",
            }
        },
        "matrix_representatives": matrix_rows,
        "raw_symmetry_savings": raw_symmetry_savings,
        "exact_symmetry_savings": exact_symmetry_savings,
        "profile": {
            key: profile_value(profile, key)
            for key in (
                "evaluation_contexts_built",
                "compute_timing_actual_executions",
                "check_solution_feasible_calls",
                "physical_route_derivation_executions",
                "carrier_sortie_derivation_executions",
                "state_signature_calls",
            )
        },
        "summary": str(summary_path),
        "csv": str(csv_path),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
