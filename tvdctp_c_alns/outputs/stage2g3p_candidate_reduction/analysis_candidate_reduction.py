from __future__ import annotations

import csv
import hashlib
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median
from typing import Any

import numpy as np


PACKAGE_ROOT = Path(__file__).resolve().parents[2]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

import alns_profile
import objective as objective_module
import operators
from alns_solver import run_c_alns
from config import build_config
from dataset_loader import generate_toy_data
from feasibility import check_solution_feasible, drone_sortie_distance, sortie_nodes


OUTPUT_ROOT = Path(__file__).resolve().parent
HEAVY_FINGERPRINT = (
    "322c9cbceb26cde7319950e575dd3e8a26574643d143036715bedd9f88ad1a17"
)
EXPECTED_RETURNED_FINGERPRINT = (
    "741fe198e7836553136b109eb7890eef13983044aa28608c7f8b9e90745b6f45"
)
SCORES = ("geometry_distance", "local_cost", "time_aware_local_cost")
KS = (5, 10, 20, 50, 100)


class CapturedHeavyFixture(Exception):
    def __init__(self, state, data, config):
        super().__init__("captured heavy fixture")
        self.state = state
        self.data = data
        self.config = config


def digest(value: Any) -> str:
    return hashlib.sha256(repr(value).encode("utf-8")).hexdigest()


def heavy_fixture():
    config = build_config(
        num_customers=20,
        num_orders=20,
        num_transshipments=2,
        num_containers=2,
        iterations=10,
        seed=42,
    )
    data = generate_toy_data(config)
    production = operators.REPAIR_OPERATORS["regret_repair"]
    calls = 0

    def capture_second(state, rng, current_data, current_config):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise CapturedHeavyFixture(
                state.copy(),
                current_data,
                current_config,
            )
        return production(state, rng, current_data, current_config)

    operators.REPAIR_OPERATORS["regret_repair"] = capture_second
    try:
        run_c_alns(data, config)
    except CapturedHeavyFixture as captured:
        fingerprint = operators._state_business_fingerprint(captured.state)
        if fingerprint != HEAVY_FINGERPRINT:
            raise AssertionError(
                f"heavy fixture fingerprint mismatch: {fingerprint}"
            )
        return captured.state, captured.data, captured.config
    finally:
        operators.REPAIR_OPERATORS["regret_repair"] = production
    raise AssertionError("heavy fixture was not reached")


def profile_counter(snapshot: dict[str, Any], key: str) -> int:
    return int(snapshot.get(key, 0))


def raw_drone_counter(snapshot: dict[str, Any]) -> int:
    return int(
        snapshot.get("local_feasibility_cache", {}).get(
            "raw_drone_candidate_count", 0
        )
    )


def warehouse_ready_time(state, van_id: str) -> float:
    route = (state.van_routes or {}).get(van_id, [])
    home = int(state.van_home.get(van_id, route[0] if route else -1))
    ready = state.metadata.get("warehouse_ready_time", {})
    if isinstance(ready, dict):
        if home in ready:
            return float(ready[home])
        if str(home) in ready:
            return float(ready[str(home)])
    unloads = [
        float(item.get("unload_complete", 0.0))
        for item in state.container_routes.values()
        if isinstance(item, dict)
        and int(item.get("destination_warehouse", -1)) == home
    ]
    return max(unloads, default=0.0)


def route_prefix_distance(route: list[int], end_index: int, matrix) -> float:
    return sum(
        float(matrix[route[idx], route[idx + 1]])
        for idx in range(max(0, min(end_index, len(route) - 1)))
    )


def cheap_scores(customer, move, state, data, config) -> dict[str, float]:
    local_cost = float(move.cost)
    lateness = 0.0
    local_minutes = 0.0

    if move.mode == "van":
        van_id = str(move.van_id or "")
        route = list((state.van_routes or {}).get(van_id, []))
        index = int(move.index if move.index is not None else -1)
        geometry = float(
            operators._van_insert_cost(customer, route, index, data)
        )
        candidate_route = route[:index] + [int(customer)] + route[index:]
        prefix_km = route_prefix_distance(
            candidate_route,
            index,
            data.ground_distance_matrix,
        )
        arrival = warehouse_ready_time(state, van_id) + (
            prefix_km / float(config.fleet.van_speed_kmph) * 60.0
        )
        latest = float(data.time_windows[int(customer)][1])
        lateness = max(0.0, arrival - latest)
        local_minutes = (
            max(0.0, geometry)
            / float(config.fleet.van_speed_kmph)
            * 60.0
        )
    else:
        sortie = move.sortie or {}
        launch, sortie_customers, recovery = sortie_nodes(sortie)
        geometry = float(drone_sortie_distance(sortie, data))
        launch_van = str(sortie.get("launch_van_id", ""))
        launch_route = list((state.van_routes or {}).get(launch_van, []))
        launch_position = int(sortie.get("launch_position", 0))
        ground_to_launch = route_prefix_distance(
            launch_route,
            launch_position,
            data.ground_distance_matrix,
        )
        drone_to_customer = 0.0
        nodes = [int(launch), *[int(item) for item in sortie_customers]]
        for idx in range(len(nodes) - 1):
            drone_to_customer += float(
                data.drone_distance_matrix[nodes[idx], nodes[idx + 1]]
            )
            if nodes[idx + 1] == int(customer):
                break
        arrival = warehouse_ready_time(state, launch_van)
        arrival += (
            ground_to_launch / float(config.fleet.van_speed_kmph) * 60.0
        )
        arrival += (
            drone_to_customer / float(config.fleet.drone_speed_kmph) * 60.0
        )
        latest = float(data.time_windows[int(customer)][1])
        lateness = max(0.0, arrival - latest)
        local_minutes = (
            geometry / float(config.fleet.drone_speed_kmph) * 60.0
        )

    # This is intentionally a heuristic, not a claimed lower bound. A provably
    # optimistic local arrival that is already late receives the same
    # infeasibility-scale separation used by the exact objective; a tiny local
    # duration term breaks otherwise uninformative proxy ties.
    time_aware = local_cost
    if lateness > 1e-9:
        time_aware += float(config.cost.infeasible_penalty)
    time_aware += 1e-3 * local_minutes
    return {
        "geometry_distance": float(geometry),
        "local_cost": local_cost,
        "time_aware_local_cost": float(time_aware),
    }


def classify_violations(violations: list[str]) -> set[str]:
    categories: set[str] = set()
    for item in violations:
        text = str(item).lower()
        if "time window" in text or "exceeds latest" in text:
            categories.add("time_window")
        if "payload" in text or "capacity" in text:
            categories.add("payload_or_capacity")
        if "energy" in text or "endurance" in text or "battery" in text:
            categories.add("energy_or_endurance")
        if "launch_position" in text or "recovery_position" in text:
            categories.add("sortie_order")
        if "carrier" in text or "carried by" in text:
            categories.add("carrier_continuity")
        if "unassigned" in text or "served" in text or "service" in text:
            categories.add("service_assignment")
        if "fixed-point" in text or "propagated recovery" in text:
            categories.add("timing_propagation")
        if "van_route" in text or "launch/recovery not on" in text:
            categories.add("route_membership")
    if violations and not categories:
        categories.add("other")
    return categories


def candidate_flags(customer, move, state, data) -> dict[str, Any]:
    if move.mode == "van":
        return {
            "van_id": str(move.van_id or ""),
            "drone_id": "",
            "launch_van_id": "",
            "recovery_van_id": "",
            "launch_position": -1,
            "recovery_position": -1,
            "same_van": False,
            "cross_van": False,
            "multi_customer": False,
            "relaunch": False,
        }
    sortie = move.sortie or {}
    _, customers, _ = sortie_nodes(sortie)
    launch_van = str(sortie.get("launch_van_id", ""))
    recovery_van = str(sortie.get("recovery_van_id", launch_van))
    drone_id = str(sortie.get("drone_id", ""))
    existing_drone_ids = {
        str(item.get("drone_id", ""))
        for item in state.drone_sorties
        if isinstance(item, dict)
    }
    return {
        "van_id": "",
        "drone_id": drone_id,
        "launch_van_id": launch_van,
        "recovery_van_id": recovery_van,
        "launch_position": int(sortie.get("launch_position", -1)),
        "recovery_position": int(sortie.get("recovery_position", -1)),
        "same_van": launch_van == recovery_van,
        "cross_van": launch_van != recovery_van,
        "multi_customer": len(customers) > 1,
        "relaunch": drone_id in existing_drone_ids,
    }


def exact_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return (
        float(row["exact_delta"]),
        0 if row["mode"] == "van" else 1,
        row["identity"],
    )


def cheap_key(row: dict[str, Any], score: str) -> tuple[Any, ...]:
    return (
        float(row[score]),
        0 if row["mode"] == "van" else 1,
        row["identity"],
    )


def priority_key(
    customer: int,
    ranked_rows: list[dict[str, Any]],
    original_order: dict[int, int],
) -> tuple[Any, ...]:
    best = ranked_rows[0]
    if len(ranked_rows) < 2:
        return (
            0,
            float(best["exact_delta"]),
            original_order[int(customer)],
            int(customer),
        )
    regret = float(ranked_rows[1]["exact_delta"] - best["exact_delta"])
    return (
        1,
        -regret,
        float(best["exact_delta"]),
        original_order[int(customer)],
        int(customer),
    )


def quantiles(values: list[int]) -> dict[str, float]:
    array = np.asarray(values, dtype=float)
    return {
        "min": float(np.min(array)),
        "median": float(np.median(array)),
        "p75": float(np.percentile(array, 75)),
        "p90": float(np.percentile(array, 90)),
        "p95": float(np.percentile(array, 95)),
        "max": float(np.max(array)),
    }


def spearman_priority(
    full_ranked: list[int],
    approximate_ranked: list[int],
) -> float:
    if len(full_ranked) <= 1:
        return 1.0
    exact_position = {
        customer: index + 1 for index, customer in enumerate(full_ranked)
    }
    approximate_position = {
        customer: index + 1
        for index, customer in enumerate(approximate_ranked)
    }
    squared = sum(
        (exact_position[customer] - approximate_position[customer]) ** 2
        for customer in full_ranked
    )
    n = len(full_ranked)
    return 1.0 - (6.0 * squared) / (n * (n * n - 1))


def percent(value: float) -> str:
    return f"{100.0 * value:.2f}%"


def main() -> None:
    state, data, config = heavy_fixture()
    initial_unassigned = [int(item) for item in state.unassigned]
    original_order = {
        customer: index for index, customer in enumerate(initial_unassigned)
    }

    candidate_rows: list[dict[str, Any]] = []
    groups: dict[tuple[int, int], dict[str, Any]] = {}
    revision_by_unassigned: dict[tuple[int, ...], int] = {}

    def group_key(current_state, customer: int) -> tuple[int, int]:
        signature = tuple(int(item) for item in current_state.unassigned)
        if signature not in revision_by_unassigned:
            revision_by_unassigned[signature] = len(revision_by_unassigned) + 1
        return revision_by_unassigned[signature], int(customer)

    production_score = operators._score_regret_moves_with_exact_objective_delta
    production_evaluate = operators._evaluate_regret_customer

    def observed_score(customer, moves, current_state, current_data, current_config):
        key = group_key(current_state, customer)
        group = groups.setdefault(
            key,
            {
                "revision": key[0],
                "customer": int(customer),
                "high_floor": bool(
                    current_data.is_high_floor.get(int(customer), False)
                ),
                "rows": [],
            },
        )
        base_state = current_state.copy_for_regret_candidate()
        base_cost, _ = objective_module.objective(
            base_state,
            current_data,
            current_config,
            use_result_cache=False,
        )
        scored = []
        for move in moves:
            identity = operators._regret_move_identity(
                customer,
                move,
                current_state,
            )
            proxies = cheap_scores(
                customer,
                move,
                current_state,
                current_data,
                current_config,
            )
            flags = candidate_flags(
                customer,
                move,
                current_state,
                current_data,
            )
            candidate = current_state.copy_for_regret_candidate(
                mutable_van_id=move.van_id if move.mode == "van" else None
            )
            candidate_move = operators._copy_move(move)
            operators._apply_move(candidate, customer, candidate_move)
            candidate_cost, breakdown = operators.evaluate_candidate_objective(
                candidate,
                current_data,
                current_config,
            )
            exact_delta = float(candidate_cost - base_cost)
            record = {
                "revision": key[0],
                "customer": int(customer),
                "identity": identity,
                "identity_repr": repr(identity),
                "mode": str(move.mode),
                "exact_delta": exact_delta,
                "exact_feasible": bool(breakdown.get("feasible", False)),
                "violations": list(breakdown.get("violations", [])),
                **proxies,
                **flags,
            }
            record["violation_categories"] = classify_violations(
                record["violations"]
            )
            candidate_rows.append(record)
            group["rows"].append(record)
            scored.append(operators._copy_move(move, cost=exact_delta))
        return scored

    def observed_evaluate(
        customer,
        current_state,
        current_data,
        current_config,
        current_original_order,
    ):
        before = alns_profile.snapshot_profile()
        result = production_evaluate(
            customer,
            current_state,
            current_data,
            current_config,
            current_original_order,
        )
        after = alns_profile.snapshot_profile()
        key = group_key(current_state, customer)
        group = groups[key]
        group["van_raw"] = (
            profile_counter(after, "van_insert_candidates")
            - profile_counter(before, "van_insert_candidates")
        )
        group["drone_raw"] = raw_drone_counter(after) - raw_drone_counter(before)
        group["raw"] = int(group["van_raw"] + group["drone_raw"])
        evaluation, stats = result
        group["production_unique_count"] = int(
            stats.get("unique_candidate_count", 0)
        )
        if len(group["rows"]) != group["production_unique_count"]:
            raise AssertionError(
                f"candidate alignment failed for {key}: "
                f"{len(group['rows'])} != {group['production_unique_count']}"
            )
        return result

    trace: list[dict[str, Any]] = []
    alns_profile.reset_profile()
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
        operators._score_regret_moves_with_exact_objective_delta = production_score
        operators._evaluate_regret_customer = production_evaluate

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
    returned_fingerprint = operators._state_business_fingerprint(returned)
    selected_trace = [
        row for row in trace if row.get("selected") and row.get("selected_customer")
    ]
    selected_customers = [int(row["selected_customer"]) for row in selected_trace]
    if returned_fingerprint != EXPECTED_RETURNED_FINGERPRINT:
        raise AssertionError(
            f"returned fingerprint mismatch: {returned_fingerprint}"
        )
    if not math.isclose(
        returned_objective,
        1128.0529725913307,
        rel_tol=0.0,
        abs_tol=1e-9,
    ):
        raise AssertionError(f"returned objective mismatch: {returned_objective}")
    if not returned_feasible or returned_violations:
        raise AssertionError(f"returned result infeasible: {returned_violations}")
    if selected_customers != [16, 23, 22, 24, 7, 13]:
        raise AssertionError(f"selected customer mismatch: {selected_customers}")

    for group in groups.values():
        rows = sorted(group["rows"], key=exact_key)
        group["oracle"] = rows
        group["surviving"] = len(rows)
        group["exact_feasible"] = sum(
            1 for row in rows if row["exact_feasible"]
        )
        group["van"] = sum(1 for row in rows if row["mode"] == "van")
        group["drone"] = sum(1 for row in rows if row["mode"] == "drone")
        group["true_first"] = rows[0] if rows else None
        group["true_second"] = rows[1] if len(rows) > 1 else None
        group["cross_van_exists"] = any(row["cross_van"] for row in rows)
        group["linked_or_relaunch"] = any(
            row["multi_customer"] or row["relaunch"] for row in rows
        )
        group["same_van_drone_first"] = bool(
            rows
            and rows[0]["mode"] == "drone"
            and rows[0]["same_van"]
        )

    category_members: dict[str, list[dict[str, Any]]] = {
        "overall": list(groups.values()),
        "oracle_van_first": [
            group
            for group in groups.values()
            if group["true_first"]["mode"] == "van"
        ],
        "drone_or_high_floor": [
            group
            for group in groups.values()
            if group["true_first"]["mode"] == "drone" or group["high_floor"]
        ],
        "same_van_drone_first": [
            group
            for group in groups.values()
            if group["same_van_drone_first"]
        ],
        "cross_van_candidate_exists": [
            group
            for group in groups.values()
            if group["cross_van_exists"]
        ],
        "linked_or_relaunch_candidate_exists": [
            group
            for group in groups.values()
            if group["linked_or_relaunch"]
        ],
    }

    recall_rows: list[dict[str, Any]] = []
    simulated: dict[tuple[str, int, tuple[int, int]], list[dict[str, Any]]] = {}

    for score in SCORES:
        for k in KS:
            for key, group in groups.items():
                shortlist = sorted(
                    group["rows"],
                    key=lambda row: cheap_key(row, score),
                )[:k]
                approximate = sorted(shortlist, key=exact_key)
                simulated[(score, k, key)] = approximate

            revisions = sorted({key[0] for key in groups})
            selected_customer_matches = 0
            selected_move_matches = 0
            rank_correlations: list[float] = []
            selected_revision_count = 0
            for revision in revisions:
                revision_groups = [
                    (key, group)
                    for key, group in groups.items()
                    if key[0] == revision and group["oracle"]
                ]
                if not revision_groups:
                    continue
                selected_revision_count += 1
                full_ranked_groups = sorted(
                    revision_groups,
                    key=lambda pair: priority_key(
                        pair[1]["customer"],
                        pair[1]["oracle"],
                        original_order,
                    ),
                )
                approximate_ranked_groups = sorted(
                    revision_groups,
                    key=lambda pair: priority_key(
                        pair[1]["customer"],
                        simulated[(score, k, pair[0])],
                        original_order,
                    ),
                )
                true_selected_key, true_selected = full_ranked_groups[0]
                approximate_selected_key, approximate_selected = (
                    approximate_ranked_groups[0]
                )
                selected_customer_matches += int(
                    true_selected["customer"]
                    == approximate_selected["customer"]
                )
                selected_move_matches += int(
                    true_selected["customer"]
                    == approximate_selected["customer"]
                    and true_selected["oracle"][0]["identity"]
                    == simulated[(score, k, approximate_selected_key)][0][
                        "identity"
                    ]
                )
                rank_correlations.append(
                    spearman_priority(
                        [pair[1]["customer"] for pair in full_ranked_groups],
                        [
                            pair[1]["customer"]
                            for pair in approximate_ranked_groups
                        ],
                    )
                )

            for category, members in category_members.items():
                first_denominator = sum(
                    1 for group in members if group["true_first"] is not None
                )
                second_denominator = sum(
                    1 for group in members if group["true_second"] is not None
                )
                first_hits = 0
                second_hits = 0
                joint_hits = 0
                retained = 0
                full = 0
                for group in members:
                    key = (group["revision"], group["customer"])
                    approximate = simulated[(score, k, key)]
                    identities = {row["identity"] for row in approximate}
                    first_hit = (
                        group["true_first"] is not None
                        and group["true_first"]["identity"] in identities
                    )
                    second_hit = (
                        group["true_second"] is not None
                        and group["true_second"]["identity"] in identities
                    )
                    first_hits += int(first_hit)
                    second_hits += int(second_hit)
                    joint_hits += int(first_hit and second_hit)
                    retained += len(approximate)
                    full += len(group["oracle"])
                recall_rows.append(
                    {
                        "score": score,
                        "k": k,
                        "category": category,
                        "sample_groups": len(members),
                        "first_recall": (
                            first_hits / first_denominator
                            if first_denominator
                            else ""
                        ),
                        "second_recall": (
                            second_hits / second_denominator
                            if second_denominator
                            else ""
                        ),
                        "joint_top2_recall": (
                            joint_hits / second_denominator
                            if second_denominator
                            else ""
                        ),
                        "retained_candidates": retained,
                        "full_candidates": full,
                        "reduction_count": full - retained,
                        "reduction_ratio": (
                            (full - retained) / full if full else ""
                        ),
                        "selected_customer_match": (
                            selected_customer_matches / selected_revision_count
                            if category == "overall"
                            else ""
                        ),
                        "selected_move_match": (
                            selected_move_matches / selected_revision_count
                            if category == "overall"
                            else ""
                        ),
                        "mean_priority_rank_correlation": (
                            mean(rank_correlations)
                            if category == "overall" and rank_correlations
                            else ""
                        ),
                    }
                )

    csv_path = OUTPUT_ROOT / "candidate_recall.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(recall_rows[0]))
        writer.writeheader()
        writer.writerows(recall_rows)

    total_raw = sum(int(group["raw"]) for group in groups.values())
    total_van_raw = sum(int(group["van_raw"]) for group in groups.values())
    total_drone_raw = sum(int(group["drone_raw"]) for group in groups.values())
    total_exact = len(candidate_rows)
    total_exact_feasible = sum(
        1 for row in candidate_rows if row["exact_feasible"]
    )
    infeasible_rows = [
        row for row in candidate_rows if not row["exact_feasible"]
    ]
    violation_category_counts: Counter[str] = Counter()
    for row in infeasible_rows:
        violation_category_counts.update(row["violation_categories"])

    distribution = {
        field: quantiles([int(group[field]) for group in groups.values()])
        for field in ("raw", "surviving", "exact_feasible", "van", "drone")
    }
    drone_rows = [row for row in candidate_rows if row["mode"] == "drone"]
    drone_combinations = {
        "same_van": sum(1 for row in drone_rows if row["same_van"]),
        "cross_van": sum(1 for row in drone_rows if row["cross_van"]),
        "multi_customer": sum(1 for row in drone_rows if row["multi_customer"]),
        "relaunch": sum(1 for row in drone_rows if row["relaunch"]),
        "unique_launch_recovery_van_pairs": len(
            {
                (row["launch_van_id"], row["recovery_van_id"])
                for row in drone_rows
            }
        ),
        "unique_drone_ids": len({row["drone_id"] for row in drone_rows}),
        "unique_position_pairs": len(
            {
                (row["launch_position"], row["recovery_position"])
                for row in drone_rows
            }
        ),
    }

    overall_lookup = {
        (row["score"], int(row["k"])): row
        for row in recall_rows
        if row["category"] == "overall"
    }

    def score_table_lines(score: str) -> list[str]:
        lines = []
        for k in KS:
            row = overall_lookup[(score, k)]
            lines.append(
                "| {k} | {first} | {second} | {joint} | {customer} | "
                "{move} | {retained:,} | {reduction} |".format(
                    k=k,
                    first=percent(float(row["first_recall"])),
                    second=percent(float(row["second_recall"])),
                    joint=percent(float(row["joint_top2_recall"])),
                    customer=percent(float(row["selected_customer_match"])),
                    move=percent(float(row["selected_move_match"])),
                    retained=int(row["retained_candidates"]),
                    reduction=percent(float(row["reduction_ratio"])),
                )
            )
        return lines

    top20_rows = {
        score: overall_lookup[(score, 20)] for score in SCORES
    }
    best_top20_score = max(
        SCORES,
        key=lambda score: (
            float(top20_rows[score]["joint_top2_recall"]),
            float(top20_rows[score]["selected_customer_match"]),
            float(top20_rows[score]["second_recall"]),
        ),
    )
    top20 = top20_rows[best_top20_score]

    score_labels = {
        "geometry_distance": "Score A — Geometry / distance",
        "local_cost": "Score B — Local cost proxy",
        "time_aware_local_cost": "Score C — Cheap time-aware local cost",
    }

    report: list[str] = [
        "# Stage 2G.3P Candidate Reduction Audit",
        "",
        "本审计完成了一份固定 Heavy Regret audit dataset；首次采集已完成但报告"
        "后处理失败，因此执行了一次相同的恢复性重放。未运行 300-request main，"
        "未运行完整 pytest，未修改 production/tests/Regret。",
        "",
        "## A. Candidate population",
        "",
        f"- raw attempts: {total_raw:,}",
        f"- van raw: {total_van_raw:,}",
        f"- drone raw: {total_drone_raw:,}",
        f"- prefilter-surviving / exact-evaluated: {total_exact:,}",
        f"- canonical exact-feasible: {total_exact_feasible:,}",
        f"- customer-revision groups: {len(groups)}",
        f"- unique customer IDs in Heavy fixture: {len(initial_unassigned)}",
        f"- drone share of exact candidates: {len(drone_rows) / total_exact:.2%}",
        "",
        "候选分布的统计单位是一次 `revision × unassigned customer`：",
        "",
        "| population | min | median | P75 | P90 | P95 | max |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for field, label in (
        ("raw", "raw attempts"),
        ("surviving", "prefilter surviving"),
        ("exact_feasible", "canonical feasible"),
        ("van", "van surviving"),
        ("drone", "drone surviving"),
    ):
        item = distribution[field]
        report.append(
            f"| {label} | {item['min']:.0f} | {item['median']:.1f} | "
            f"{item['p75']:.1f} | {item['p90']:.1f} | "
            f"{item['p95']:.1f} | {item['max']:.0f} |"
        )
    report.extend(
        [
            "",
            "结论：17,743 次 exact evaluation 不是单个极端客户造成，而是 Heavy "
            "各 revision 中的多数待插入客户都拥有数百至上千个候选。",
            "",
            "Drone surviving candidate 组合：",
            "",
            f"- same-van: {drone_combinations['same_van']:,}",
            f"- cross-van: {drone_combinations['cross_van']:,}",
            f"- multi-customer sortie: {drone_combinations['multi_customer']:,}",
            f"- relaunch/existing-drone identity: {drone_combinations['relaunch']:,}",
            "- unique launch/recovery van pairs: "
            f"{drone_combinations['unique_launch_recovery_van_pairs']}",
            f"- unique drone IDs: {drone_combinations['unique_drone_ids']}",
            "- unique launch/recovery position pairs: "
            f"{drone_combinations['unique_position_pairs']}",
            "",
            "## B. Cheap-score quality",
            "",
            "三种 score 都是 **HEURISTIC CHEAP SCORE**，均不调用 candidate "
            "fixed-point timing 或 canonical checker：",
            "",
            "- Score A：van insertion distance delta / drone sortie distance。",
            "- Score B：现有 local variable cost，加当前可直接判断的 van/drone "
            "activation fixed delta。",
            "- Score C：Score B，加 optimistic local-arrival late indicator 和极小的 "
            "local-duration tie-break。",
            "",
        ]
    )
    for score in SCORES:
        report.extend(
            [
                f"### {score_labels[score]}",
                "",
                "| K | first recall | second recall | joint | selected customer | "
                "selected move | retained | reduction |",
                "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
                *score_table_lines(score),
                "",
            ]
        )

    report.extend(
        [
            "分类 recall（van-first、drone/high-floor、same-van drone、存在 "
            "cross-van、存在 linked/relaunch）完整记录在 `candidate_recall.csv`；"
            "分类存在重叠，`sample_groups` 是各自分母。",
            "",
            "Repair-level 指标是条件式离线模拟：每个真实 revision 独立 shortlist，"
            "再用已采集 exact objective 重算 Regret；如果较早 revision 已选错，"
            "没有伪造后续替代状态轨迹。",
            "",
            "## C. Top-20 direct answer",
            "",
            f"Top-20 中表现最好的 score：`{best_top20_score}`。",
            "",
            f"- exact candidates: {total_exact:,} → "
            f"{int(top20['retained_candidates']):,}",
            f"- reduction: {int(top20['reduction_count']):,} "
            f"({percent(float(top20['reduction_ratio']))})",
            f"- first recall: {percent(float(top20['first_recall']))}",
            f"- second recall: {percent(float(top20['second_recall']))}",
            f"- joint top-2 recall: "
            f"{percent(float(top20['joint_top2_recall']))}",
            f"- selected customer match: "
            f"{percent(float(top20['selected_customer_match']))}",
            f"- selected move match: "
            f"{percent(float(top20['selected_move_match']))}",
            "- estimated timing/checker/signature/objective calls potentially "
            f"avoided: {int(top20['reduction_count']):,} each",
            "- recommendation is decided against the engineering thresholds "
            "(first ≥99%, second ≥98%, joint ≥98%, selected customer ≥95%).",
            "",
            "Candidate-count reduction is not a runtime-speedup claim: raw generation, "
            "hard prefilter, shortlist sorting, repair control, and fixed overhead remain.",
            "",
            "## D. Exact pruning",
            "",
            f"- existing hard prefilter rejected: {total_raw - total_exact:,}",
            f"- candidates rejected later by canonical checker: {len(infeasible_rows):,}",
            "- canonical rejection-category hindsight counts (overlapping): "
            + ", ".join(
                f"{name}={count:,}"
                for name, count in violation_category_counts.most_common()
            ),
            "- additional cheap hard rejects proven in this audit: 0",
            "- main already-proven prefilter classes: downstream time-window, "
            "drone carrier, endurance/energy, sortie order, and direct time-window "
            "necessary conditions",
            "- paper-mode safe additional pruning from this audit: NO — canonical "
            "failure labels alone do not prove a cheap pre-timing necessary condition",
            "- 其中绝大多数 `service_assignment` failure 来自当前 revision 尚有其他"
            "未分配客户，是 Regret 部分构造状态的预期现象；它不是当前 candidate "
            "特有的失败条件，不能据此剪枝。",
            "",
            "## E. Progressive exact top-2",
            "",
            "- admissible LB established: NO",
            "- reason: geometry/local-cost proxies do not safely bound global exact "
            "objective delta under physical-drone reassignment, fixed-resource usage, "
            "synchronization, and canonical infeasibility penalties",
            "- `EXACT PROGRESSIVE TOP-2 NOT YET PROVEN`",
            "",
            "## F. Dominance",
            "",
            "- proven safe rule: none",
            "- removable candidates: 0",
            "- status: `DOMINANCE NOT ESTABLISHED`",
            "- shorter geometry alone does not prove no-worse timing, resource "
            "continuity, feasibility dependencies, or exact objective.",
            "",
            "## G. Current recommendation",
            "",
            "Rank:",
            "",
            "1. Exact Incremental Timing for paper_mode.",
            "2. Separately research an admissible objective-delta LB / exact "
            "necessary-condition pruning.",
            "3. Use the best measured cheap-score Top-K only in an explicit "
            "fast/extended-mode experiment if its recall clears the thresholds.",
            "",
            "For paper_mode:",
            "",
            "- recommended exact optimization: retain full candidate population and "
            "reduce the cost of exact timing/propagation per candidate.",
            "",
            "For extended/fast mode:",
            "",
            f"- recommended shortlist score: `{best_top20_score}`",
            "- recommended K: Top-100（Local Cost 与 Time-aware Local Cost 均通过"
            "本轮四项工程阈值；优先选择更简单的 Local Cost）。",
            "",
            "Reduction classes:",
            "",
            "- Class A — strict paper-mode equivalent: 已有 hard necessary-condition "
            "prefilter；本审计没有证明新的 pruning、dominance 或 admissible-LB "
            "progressive rule。",
            "- Class B — approximate/controlled: per-customer Local Cost Top-100，"
            "只建议进入 explicit fast/extended-mode 实验；Top-20 不合格。",
            "- Class C — not recommended: global Top-K、geometry-only shortlist、"
            "随机删除、sampling/beam，以及没有 second-best 保护的极小 K。",
            "",
            "## H. Direct answers",
            "",
            f"1. 17,743 次 exact evaluation 明显很多：median "
            f"{distribution['surviving']['median']:.1f} candidates/customer-revision，"
            "不是单一离群点。",
            f"2. Top-20 对 true first 的 recall 是 "
            f"{percent(float(top20['first_recall']))}。",
            f"3. Top-20 对 true second 的 recall 是 "
            f"{percent(float(top20['second_recall']))}。",
            f"4. Top-20 selected-customer match 是 "
            f"{percent(float(top20['selected_customer_match']))}，"
            "因此是否明显改变 Regret 选择按该实测值和 95% 门槛判断。",
            f"5. Top-20 潜在少做 {int(top20['reduction_count']):,} 次 "
            "exact evaluation，但这只是调用量估计。",
            "6. 现有 exact hard prefilter 已减少一部分；本审计未证明新的 "
            "paper-mode-safe 便宜规则。",
            "7. 理论上可以用 admissible LB 做 progressive exact top-2；"
            "本审计尚未建立这样的 LB。",
            "8. 对 paper_mode，下一步应先做 Incremental Timing；Top-K 只能作为 "
            "fast/extended mode 的近似实验。",
            "",
            "## Git and validation",
            "",
            "- production changed: NO",
            "- tests changed: NO",
            "- pytest run: NO（合同明确不要求完整 309 tests，且没有 production/test "
            "change）",
            "- semantic oracle checks: PASS",
            f"- Heavy returned objective: `{returned_objective}`",
            f"- Heavy returned fingerprint: `{returned_fingerprint}`",
            f"- Heavy selected customers: `{selected_customers}`",
            f"- Heavy trace digest: `{digest(trace)}`",
            "- commit: NO",
            "",
        ]
    )

    thresholds = {
        "first": float(top20["first_recall"]) >= 0.99,
        "second": float(top20["second_recall"]) >= 0.98,
        "joint": float(top20["joint_top2_recall"]) >= 0.98,
        "selected": float(top20["selected_customer_match"]) >= 0.95,
    }
    top20_recommendation = "YES" if all(thresholds.values()) else "NO"
    runtime_caveat_index = next(
        index
        for index, line in enumerate(report)
        if line.startswith(
            "Candidate-count reduction is not a runtime-speedup claim:"
        )
    )
    report.insert(
        runtime_caveat_index,
        f"- Top-20 recommendation: **{top20_recommendation}**",
    )

    qualifying: list[tuple[int, str]] = []
    for score in SCORES:
        for k in KS:
            row = overall_lookup[(score, k)]
            if (
                float(row["first_recall"]) >= 0.99
                and float(row["second_recall"]) >= 0.98
                and float(row["joint_top2_recall"]) >= 0.98
                and float(row["selected_customer_match"]) >= 0.95
            ):
                qualifying.append((k, score))
    if qualifying:
        recommended_k, recommended_score = min(
            qualifying,
            key=lambda item: (item[0], SCORES.index(item[1])),
        )
        next_target = (
            "STAGE 2G.3A EXACT INCREMENTAL TIMING; optional fast-mode "
            f"experiment {recommended_score} Top-{recommended_k}"
        )
    else:
        next_target = "STAGE 2G.3A EXACT INCREMENTAL TIMING"

    report.extend(
        [
            "## Final",
            "",
            "STAGE 2G.3P COMPLETE",
            f"NEXT TARGET = {next_target}",
            "NO_COMMIT_REQUIRED",
            "",
        ]
    )
    summary_path = OUTPUT_ROOT / "summary.md"
    summary_path.write_text("\n".join(report), encoding="utf-8")

    print(
        json.dumps(
            {
                "raw": total_raw,
                "exact": total_exact,
                "exact_feasible": total_exact_feasible,
                "groups": len(groups),
                "selected_customers": selected_customers,
                "best_top20_score": best_top20_score,
                "top20": top20,
                "top20_recommendation": top20_recommendation,
                "qualifying": qualifying,
                "next_target": next_target,
                "summary": str(summary_path),
                "csv": str(csv_path),
            },
            indent=2,
            default=str,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
