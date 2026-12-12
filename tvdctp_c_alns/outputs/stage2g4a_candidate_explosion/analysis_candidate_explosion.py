from __future__ import annotations

import csv
import importlib.util
import json
import math
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Callable

import numpy as np


PACKAGE_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_ROOT = Path(__file__).resolve().parent
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

HELPER_PATH = (
    PACKAGE_ROOT
    / "outputs"
    / "stage2g3p_candidate_reduction"
    / "analysis_candidate_reduction.py"
)
SPEC = importlib.util.spec_from_file_location("stage2g3p_helpers", HELPER_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"cannot load Heavy helper: {HELPER_PATH}")
helpers = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(helpers)

import alns_profile
import objective as objective_module
import operators
from feasibility import check_solution_feasible, sortie_nodes


EXPECTED_RAW = 32718
EXPECTED_VAN_RAW = 204
EXPECTED_DRONE_RAW = 32514
EXPECTED_EXACT = 17743
EXPECTED_RETURNED_OBJECTIVE = 1128.0529725913307
EXPECTED_RETURNED_FINGERPRINT = (
    "741fe198e7836553136b109eb7890eef13983044aa28608c7f8b9e90745b6f45"
)
EXPECTED_SELECTED = [16, 23, 22, 24, 7, 13]


def pct(count: int | float, denominator: int | float) -> str:
    if not denominator:
        return "0.00%"
    return f"{100.0 * float(count) / float(denominator):.2f}%"


def stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def drone_history_signature(state: Any, drone_id: str) -> tuple[Any, ...]:
    """Resource signature used only for the offline homogeneous-drone audit."""

    history = []
    for sortie in state.drone_sorties:
        if not isinstance(sortie, dict):
            continue
        if str(sortie.get("drone_id", "")) != str(drone_id):
            continue
        launch, customers, recovery = sortie_nodes(sortie)
        history.append(
            (
                str(sortie.get("launch_van_id", "")),
                int(launch),
                int(sortie.get("launch_position", -1)),
                tuple(int(item) for item in customers),
                str(
                    sortie.get(
                        "recovery_van_id",
                        sortie.get("launch_van_id", ""),
                    )
                ),
                int(recovery),
                int(sortie.get("recovery_position", -1)),
                round(float(sortie.get("launch_time", 0.0)), 9),
                round(float(sortie.get("recovery_time", 0.0)), 9),
            )
        )
    return (
        str(state.drone_initial_carrier.get(str(drone_id), "")),
        tuple(history),
    )


def sortie_fields(
    *,
    revision: int,
    customer: int,
    sortie: dict[str, Any],
    state: Any,
) -> dict[str, Any]:
    launch, customers, recovery = sortie_nodes(sortie)
    launch_van = str(sortie.get("launch_van_id", ""))
    recovery_van = str(sortie.get("recovery_van_id", launch_van))
    drone_id = str(sortie.get("drone_id", ""))
    launch_position = int(sortie.get("launch_position", -1))
    recovery_position = int(sortie.get("recovery_position", -1))
    existing_drone_ids = {
        str(item.get("drone_id", ""))
        for item in state.drone_sorties
        if isinstance(item, dict)
    }
    initial_carrier = str(state.drone_initial_carrier.get(drone_id, ""))
    customer_tuple = tuple(int(item) for item in customers)
    same_van = launch_van == recovery_van
    relaunch = drone_id in existing_drone_ids
    equivalence = drone_history_signature(state, drone_id)
    prefix = (int(revision), int(customer))
    full_identity = operators._regret_move_identity(
        int(customer),
        operators.InsertionMove(
            mode="drone",
            cost=0.0,
            sortie=dict(sortie) | {"customers": list(customer_tuple)},
        ),
        state,
    )
    structural_without_drone = (
        prefix,
        customer_tuple,
        launch_van,
        int(launch),
        launch_position,
        recovery_van,
        int(recovery),
        recovery_position,
    )
    symmetry_identity = (
        prefix,
        equivalence,
        customer_tuple,
        launch_van,
        int(launch),
        launch_position,
        recovery_van,
        int(recovery),
        recovery_position,
    )
    physical_point_identity = (
        prefix,
        drone_id,
        customer_tuple,
        launch_van,
        int(launch),
        recovery_van,
        int(recovery),
    )
    position_group = (
        prefix,
        drone_id,
        customer_tuple,
        launch_van,
        recovery_van,
    )
    return {
        "revision": int(revision),
        "customer": int(customer),
        "customer_tuple": customer_tuple,
        "tuple_size": len(customer_tuple),
        "drone_id": drone_id,
        "drone_equivalence": equivalence,
        "initial_carrier": initial_carrier,
        "launch_van": launch_van,
        "launch_node": int(launch),
        "launch_position": launch_position,
        "recovery_van": recovery_van,
        "recovery_node": int(recovery),
        "recovery_position": recovery_position,
        "same_van": same_van,
        "cross_van": not same_van,
        "relaunch": relaunch,
        "historical_carrier_transfer": initial_carrier != launch_van,
        "proposed_carrier_transfer": launch_van != recovery_van,
        "full_identity": (prefix, full_identity),
        "symmetry_identity": symmetry_identity,
        "structural_without_drone": structural_without_drone,
        "physical_point_identity": physical_point_identity,
        "position_group": position_group,
    }


class ExclusiveTimer:
    def __init__(self) -> None:
        self.values: dict[str, dict[str, float | int]] = defaultdict(
            lambda: {
                "calls": 0,
                "inclusive_seconds": 0.0,
                "exclusive_seconds": 0.0,
            }
        )
        self.stack: list[dict[str, float]] = []

    def call(
        self,
        name: str,
        function: Callable[..., Any],
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        frame = {"child_seconds": 0.0}
        self.stack.append(frame)
        started = time.perf_counter()
        try:
            return function(*args, **kwargs)
        finally:
            elapsed = time.perf_counter() - started
            self.stack.pop()
            item = self.values[name]
            item["calls"] = int(item["calls"]) + 1
            item["inclusive_seconds"] = (
                float(item["inclusive_seconds"]) + elapsed
            )
            item["exclusive_seconds"] = (
                float(item["exclusive_seconds"])
                + max(0.0, elapsed - frame["child_seconds"])
            )
            if self.stack:
                self.stack[-1]["child_seconds"] += elapsed

    def wrapper(
        self,
        name: str,
        function: Callable[..., Any],
    ) -> Callable[..., Any]:
        def measured(*args: Any, **kwargs: Any) -> Any:
            return self.call(name, function, *args, **kwargs)

        measured.__name__ = getattr(function, "__name__", name)
        return measured


def replay_raw_pipeline(
    groups: dict[tuple[int, int], dict[str, Any]],
    data: Any,
    config: Any,
) -> dict[str, Any]:
    registry = ExclusiveTimer()
    restorers: list[Callable[[], None]] = []

    def patch(attribute: str, category: str) -> None:
        original = getattr(operators, attribute)
        setattr(operators, attribute, registry.wrapper(category, original))
        restorers.append(lambda: setattr(operators, attribute, original))

    patch("_extend_drone_customers", "tuple_extension_and_geometry")
    patch("_candidate_drones_for_launch_van", "eligible_drone_discovery")
    patch("_make_drone_sortie", "descriptor_construction")
    patch("_drone_local_feasibility_cache_key", "descriptor_identity")
    patch("_drone_insert_hard_feasible", "hard_prefilter")
    patch("_drone_physical_local_check", "physical_and_carrier_check")
    patch("_drone_downstream_route_feasible", "downstream_route_check")
    patch("drone_sortie_distance", "cheap_geometry")
    patch("drone_sortie_energy", "cheap_energy")
    patch("drone_sortie_peak_payload", "cheap_payload")

    total_started = time.perf_counter()
    returned_moves = 0
    alns_profile.reset_profile()
    try:
        for key in sorted(groups):
            group = groups[key]
            alns_profile.begin_local_feasibility_scope()
            try:
                moves = operators._enumerate_feasible_drone_moves(
                    int(group["customer"]),
                    group["state_snapshot"],
                    data,
                    config,
                )
                returned_moves += len(moves)
            finally:
                alns_profile.end_local_feasibility_scope()
    finally:
        total_seconds = time.perf_counter() - total_started
        for restore in reversed(restorers):
            restore()

    exclusive_sum = sum(
        float(item["exclusive_seconds"])
        for item in registry.values.values()
    )
    return {
        "wall_seconds": total_seconds,
        "returned_moves": returned_moves,
        "unwrapped_loop_and_bookkeeping_seconds": max(
            0.0,
            total_seconds - exclusive_sum,
        ),
        "timers": {
            name: dict(value)
            for name, value in sorted(registry.values.items())
        },
        "profile": alns_profile.snapshot_profile(),
    }


def exact_order(row: dict[str, Any]) -> tuple[Any, ...]:
    return (
        float(row["exact_delta"]),
        0 if row["mode"] == "van" else 1,
        row["identity"],
    )


def structural_group_key(
    name: str,
    row: dict[str, Any],
) -> tuple[Any, ...]:
    if row["mode"] == "van":
        if name == "C":
            return ("van",)
        return ("van", row["van_id"])
    if name == "A":
        return ("drone", row["launch_van"])
    if name == "B":
        return (
            "drone",
            row["drone_id"],
            row["launch_van"],
            row["recovery_van"],
        )
    if name == "C":
        return (
            "drone",
            "same" if row["same_van"] else "cross",
            "multi" if row["tuple_size"] > 1 else "single",
            "relaunch" if row["relaunch"] else "fresh",
        )
    if name == "D":
        return (
            "drone",
            row["customer_tuple"],
            row["launch_van"],
            row["recovery_van"],
            row["drone_equivalence"],
        )
    raise ValueError(name)


def simulate_grouping(
    name: str,
    keep: int,
    groups: dict[tuple[int, int], dict[str, Any]],
    original_order: dict[int, int],
) -> dict[str, Any]:
    retained_by_group: dict[tuple[int, int], list[dict[str, Any]]] = {}
    full_count = 0
    retained_count = 0
    first_hits = 0
    second_hits = 0
    second_denominator = 0
    for key, group in groups.items():
        buckets: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
        for row in group["rows"]:
            buckets[structural_group_key(name, row)].append(row)
        retained = []
        for rows in buckets.values():
            retained.extend(sorted(rows, key=exact_order)[:keep])
        retained = sorted(retained, key=exact_order)
        retained_by_group[key] = retained
        full = group["oracle"]
        full_count += len(full)
        retained_count += len(retained)
        identities = {row["identity"] for row in retained}
        first_hits += int(full[0]["identity"] in identities)
        if len(full) > 1:
            second_denominator += 1
            second_hits += int(full[1]["identity"] in identities)

    selected_customer_hits = 0
    selected_move_hits = 0
    revision_count = 0
    revisions = sorted({key[0] for key in groups})
    for revision in revisions:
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
        compressed_selected = min(
            members,
            key=lambda pair: helpers.priority_key(
                pair[1]["customer"],
                retained_by_group[pair[0]],
                original_order,
            ),
        )
        selected_customer_hits += int(
            full_selected[1]["customer"]
            == compressed_selected[1]["customer"]
        )
        selected_move_hits += int(
            full_selected[1]["oracle"][0]["identity"]
            == retained_by_group[compressed_selected[0]][0]["identity"]
        )

    return {
        "grouping": name,
        "keep_per_group": keep,
        "full_candidates": full_count,
        "retained_candidates": retained_count,
        "reduction_count": full_count - retained_count,
        "reduction_ratio": (
            (full_count - retained_count) / full_count if full_count else 0.0
        ),
        "first_recall": first_hits / len(groups),
        "second_recall": (
            second_hits / second_denominator if second_denominator else 1.0
        ),
        "selected_customer_match": (
            selected_customer_hits / revision_count if revision_count else 1.0
        ),
        "selected_move_match": (
            selected_move_hits / revision_count if revision_count else 1.0
        ),
    }


def candidate_breakdown_row(group: dict[str, Any]) -> dict[str, Any]:
    raw = group["raw_rows"]
    eligible_by_launch: dict[str, set[str]] = defaultdict(set)
    for row in raw:
        eligible_by_launch[row["launch_van"]].add(row["drone_id"])
    launch_choices = {
        (
            row["launch_van"],
            row["launch_position"],
            row["launch_node"],
        )
        for row in raw
    }
    recovery_choices = {
        (
            row["recovery_van"],
            row["recovery_position"],
            row["recovery_node"],
        )
        for row in raw
    }
    tuples = {row["customer_tuple"] for row in raw}
    move_identities = {row["full_identity"] for row in raw}
    symmetry_identities = {row["symmetry_identity"] for row in raw}
    structural_identities = {
        row["structural_without_drone"] for row in raw
    }
    physical_identities = {
        row["physical_point_identity"] for row in raw
    }
    return {
        "revision": int(group["revision"]),
        "customer": int(group["customer"]),
        "high_floor": bool(group["high_floor"]),
        "unassigned_count": int(group["unassigned_count"]),
        "customer_tuple_count": len(tuples),
        "multi_customer_tuple_count": sum(
            1 for item in tuples if len(item) > 1
        ),
        "eligible_drones": len({row["drone_id"] for row in raw}),
        "eligible_drones_by_launch_van": stable_json(
            {
                van: sorted(drones)
                for van, drones in sorted(eligible_by_launch.items())
            }
        ),
        "launch_vans": len({row["launch_van"] for row in raw}),
        "recovery_vans": len({row["recovery_van"] for row in raw}),
        "launch_route_positions": len(launch_choices),
        "recovery_route_positions": len(recovery_choices),
        "van_pairs": len(
            {
                (row["launch_van"], row["recovery_van"])
                for row in raw
            }
        ),
        "same_van_raw": sum(1 for row in raw if row["same_van"]),
        "cross_van_raw": sum(1 for row in raw if row["cross_van"]),
        "single_customer_raw": sum(
            1 for row in raw if row["tuple_size"] == 1
        ),
        "multi_customer_raw": sum(
            1 for row in raw if row["tuple_size"] > 1
        ),
        "relaunch_raw": sum(1 for row in raw if row["relaunch"]),
        "historical_carrier_transfer_raw": sum(
            1 for row in raw if row["historical_carrier_transfer"]
        ),
        "proposed_carrier_transfer_raw": sum(
            1 for row in raw if row["proposed_carrier_transfer"]
        ),
        "raw_drone_descriptors": len(raw),
        "unique_move_identities": len(move_identities),
        "symmetry_normalized_business_candidates": len(symmetry_identities),
        "drone_id_agnostic_structures": len(structural_identities),
        "position_collapsed_physical_candidates": len(physical_identities),
        "prefilter_surviving_drone": int(group["surviving_drone"]),
        "prefilter_surviving_total": int(group["surviving"]),
        "van_raw": int(group["van_raw"]),
        "total_raw": int(group["raw"]),
    }


def representative_lines(
    label: str,
    row: dict[str, Any],
) -> list[str]:
    return [
        f"### {label}: revision {row['revision']}, customer {row['customer']}",
        "",
        f"- unassigned customers: {row['unassigned_count']}",
        f"- customer tuples: {row['customer_tuple_count']} "
        f"(multi-customer {row['multi_customer_tuple_count']})",
        f"- eligible drones: {row['eligible_drones']}",
        f"- eligible drones by launch van: "
        f"`{row['eligible_drones_by_launch_van']}`",
        f"- launch vans / route positions: {row['launch_vans']} / "
        f"{row['launch_route_positions']}",
        f"- recovery vans / route positions: {row['recovery_vans']} / "
        f"{row['recovery_route_positions']}",
        f"- launch/recovery van pairs: {row['van_pairs']}",
        f"- same-van / cross-van generated: {row['same_van_raw']} / "
        f"{row['cross_van_raw']}",
        f"- single / multi-customer generated: "
        f"{row['single_customer_raw']} / {row['multi_customer_raw']}",
        f"- relaunch-tagged: {row['relaunch_raw']}",
        f"- raw drone total: **{row['raw_drone_descriptors']}**",
        f"- prefilter-surviving drone: {row['prefilter_surviving_drone']}",
        "",
    ]


def main() -> None:
    state, data, config = helpers.heavy_fixture()
    initial_unassigned = [int(item) for item in state.unassigned]
    original_order = {
        customer: index for index, customer in enumerate(initial_unassigned)
    }
    revision_by_unassigned: dict[tuple[int, ...], int] = {}
    groups: dict[tuple[int, int], dict[str, Any]] = {}
    active: dict[str, Any] = {"key": None}

    def group_key(current_state: Any, customer: int) -> tuple[int, int]:
        signature = tuple(int(item) for item in current_state.unassigned)
        if signature not in revision_by_unassigned:
            revision_by_unassigned[signature] = len(revision_by_unassigned) + 1
        return revision_by_unassigned[signature], int(customer)

    production_key = operators._drone_local_feasibility_cache_key
    production_score = operators._score_regret_moves_with_exact_objective_delta
    production_evaluate = operators._evaluate_regret_customer

    def observed_key(customers, sortie, current_state):
        result = production_key(customers, sortie, current_state)
        key = active.get("key")
        if key is not None:
            group = groups[key]
            group["raw_rows"].append(
                sortie_fields(
                    revision=key[0],
                    customer=key[1],
                    sortie=sortie,
                    state=current_state,
                )
            )
        return result

    def observed_score(
        customer,
        moves,
        current_state,
        current_data,
        current_config,
    ):
        scored = production_score(
            customer,
            moves,
            current_state,
            current_data,
            current_config,
        )
        key = group_key(current_state, customer)
        group = groups[key]
        if len(moves) != len(scored):
            raise AssertionError("production scoring changed candidate count")
        for move, scored_move in zip(moves, scored):
            identity = operators._regret_move_identity(
                customer,
                move,
                current_state,
            )
            if move.mode == "van":
                row = {
                    "revision": key[0],
                    "customer": int(customer),
                    "mode": "van",
                    "identity": identity,
                    "exact_delta": float(scored_move.cost),
                    "van_id": str(move.van_id or ""),
                    "drone_id": "",
                    "drone_equivalence": (),
                    "launch_van": "",
                    "recovery_van": "",
                    "customer_tuple": (int(customer),),
                    "tuple_size": 1,
                    "same_van": False,
                    "cross_van": False,
                    "relaunch": False,
                }
            else:
                fields = sortie_fields(
                    revision=key[0],
                    customer=int(customer),
                    sortie=move.sortie or {},
                    state=current_state,
                )
                row = {
                    "revision": key[0],
                    "customer": int(customer),
                    "mode": "drone",
                    "identity": identity,
                    "exact_delta": float(scored_move.cost),
                    "van_id": "",
                    **fields,
                }
            group["rows"].append(row)
        return scored

    def observed_evaluate(
        customer,
        current_state,
        current_data,
        current_config,
        current_original_order,
    ):
        key = group_key(current_state, customer)
        group = groups.setdefault(
            key,
            {
                "revision": key[0],
                "customer": int(customer),
                "high_floor": bool(
                    current_data.is_high_floor.get(int(customer), False)
                ),
                "unassigned_count": len(current_state.unassigned),
                "rows": [],
                "raw_rows": [],
                "state_snapshot": current_state.copy(),
            },
        )
        before = alns_profile.snapshot_profile()
        active["key"] = key
        try:
            result = production_evaluate(
                customer,
                current_state,
                current_data,
                current_config,
                current_original_order,
            )
        finally:
            active["key"] = None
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
        if len(group["raw_rows"]) != group["drone_raw"]:
            raise AssertionError(
                f"raw descriptor capture mismatch for {key}: "
                f"{len(group['raw_rows'])} != {group['drone_raw']}"
            )
        if len(group["rows"]) != group["production_unique_count"]:
            raise AssertionError(
                f"exact candidate capture mismatch for {key}: "
                f"{len(group['rows'])} != {group['production_unique_count']}"
            )
        return result

    trace: list[dict[str, Any]] = []
    alns_profile.reset_profile()
    operators._drone_local_feasibility_cache_key = observed_key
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
    selected_customers = [
        int(row["selected_customer"])
        for row in trace
        if row.get("selected") and row.get("selected_customer") is not None
    ]
    if not math.isclose(
        returned_objective,
        EXPECTED_RETURNED_OBJECTIVE,
        rel_tol=0.0,
        abs_tol=1e-9,
    ):
        raise AssertionError(f"Heavy objective drift: {returned_objective}")
    if returned_fingerprint != EXPECTED_RETURNED_FINGERPRINT:
        raise AssertionError(f"Heavy fingerprint drift: {returned_fingerprint}")
    if not returned_feasible or returned_violations:
        raise AssertionError(f"Heavy feasibility drift: {returned_violations}")
    if selected_customers != EXPECTED_SELECTED:
        raise AssertionError(f"Heavy selected-customer drift: {selected_customers}")

    for group in groups.values():
        group["oracle"] = sorted(group["rows"], key=exact_order)
        group["surviving"] = len(group["oracle"])
        group["surviving_drone"] = sum(
            1 for row in group["oracle"] if row["mode"] == "drone"
        )

    total_raw = sum(int(group["raw"]) for group in groups.values())
    total_van_raw = sum(int(group["van_raw"]) for group in groups.values())
    total_drone_raw = sum(
        int(group["drone_raw"]) for group in groups.values()
    )
    total_exact = sum(len(group["rows"]) for group in groups.values())
    if (
        total_raw,
        total_van_raw,
        total_drone_raw,
        total_exact,
    ) != (
        EXPECTED_RAW,
        EXPECTED_VAN_RAW,
        EXPECTED_DRONE_RAW,
        EXPECTED_EXACT,
    ):
        raise AssertionError(
            "Heavy count drift: "
            f"{total_raw}, {total_van_raw}, {total_drone_raw}, {total_exact}"
        )

    raw_rows = [
        row for group in groups.values() for row in group["raw_rows"]
    ]
    move_identities = {row["full_identity"] for row in raw_rows}
    symmetry_identities = {row["symmetry_identity"] for row in raw_rows}
    structural_identities = {
        row["structural_without_drone"] for row in raw_rows
    }
    physical_identities = {
        row["physical_point_identity"] for row in raw_rows
    }
    position_groups = {row["position_group"] for row in raw_rows}

    mutually_exclusive = Counter()
    for row in raw_rows:
        mutually_exclusive[
            "_".join(
                (
                    "same" if row["same_van"] else "cross",
                    "multi" if row["tuple_size"] > 1 else "single",
                    "relaunch" if row["relaunch"] else "fresh",
                )
            )
        ] += 1

    breakdown_rows = [
        candidate_breakdown_row(group)
        for _, group in sorted(groups.items())
    ]
    csv_path = OUTPUT_ROOT / "candidate_breakdown.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=list(breakdown_rows[0]),
        )
        writer.writeheader()
        writer.writerows(breakdown_rows)

    compression_rows = [
        simulate_grouping(name, keep, groups, original_order)
        for name in ("A", "B", "C", "D")
        for keep in (1, 2)
    ]

    raw_pipeline = replay_raw_pipeline(groups, data, config)
    profile = raw_pipeline["profile"]
    replay_raw = helpers.raw_drone_counter(profile)
    if replay_raw != EXPECTED_DRONE_RAW:
        raise AssertionError(
            f"raw replay count drift: {replay_raw} != {EXPECTED_DRONE_RAW}"
        )

    drone_counts = [row["raw_drone_descriptors"] for row in breakdown_rows]
    median_count = statistics.median(drone_counts)
    positive_sorted = sorted(
        (row for row in breakdown_rows if row["raw_drone_descriptors"] > 0),
        key=lambda row: row["raw_drone_descriptors"],
    )
    ordinary_target = float(np.percentile(drone_counts, 25))
    ordinary = min(
        positive_sorted,
        key=lambda row: abs(
            row["raw_drone_descriptors"] - ordinary_target
        ),
    )
    median_row = min(
        positive_sorted,
        key=lambda row: abs(row["raw_drone_descriptors"] - median_count),
    )
    maximum = max(
        breakdown_rows,
        key=lambda row: row["raw_drone_descriptors"],
    )

    same_count = sum(1 for row in raw_rows if row["same_van"])
    cross_count = total_drone_raw - same_count
    single_count = sum(1 for row in raw_rows if row["tuple_size"] == 1)
    multi_count = total_drone_raw - single_count
    relaunch_count = sum(1 for row in raw_rows if row["relaunch"])
    historical_transfer_count = sum(
        1 for row in raw_rows if row["historical_carrier_transfer"]
    )
    transfer_union_count = sum(
        1
        for row in raw_rows
        if row["historical_carrier_transfer"]
        or row["proposed_carrier_transfer"]
    )
    fresh_single_count = sum(
        1
        for row in raw_rows
        if row["tuple_size"] == 1 and not row["relaunch"]
    )

    timer = raw_pipeline["timers"]
    known_floor = 2.011 + 7.943
    report: list[str] = [
        "# Stage 2G.4A Candidate Explosion Root-Cause Audit",
        "",
        "本阶段仅做只读审计；没有修改 production、tests、paper_mode、"
        "Top-K、Checker 或 Incremental Timing。",
        "",
        "## A. Git",
        "",
        "- HEAD: `82336906e2299dfce49190418e9ca03a3796a67d`",
        "- production changed: NO",
        "- tests changed: NO",
        "- commit: NO",
        "",
        "## B. Heavy candidate decomposition",
        "",
        f"- total raw: {total_raw:,}",
        f"- van raw: {total_van_raw:,}",
        f"- drone raw: {total_drone_raw:,}",
        f"- exact evaluated: {total_exact:,}",
        f"- customer-revision groups: {len(groups)}",
        "",
        "当前真实代码的 drone raw 枚举公式是：",
        "",
        "`Σ customer_tuple Σ launch_van Σ legal_launch_position "
        "eligible_drones(launch_van) Σ recovery_van "
        "Σ legal_recovery_position`。",
        "",
        "其中 `customer_tuple` 不是全组合枚举，而是对每个 launch/recovery "
        "锚点运行 `_extend_drone_customers` 后去重得到的贪心扩展 tuple。"
        "对每个 tuple，后续五重循环再完整展开。",
        "",
        "### Drone breakdown（标签有重叠）",
        "",
        f"- same-van: {same_count:,} ({pct(same_count, total_drone_raw)})",
        f"- cross-van: {cross_count:,} ({pct(cross_count, total_drone_raw)})",
        f"- new sortie operation: {total_drone_raw:,} (100.00%)",
        "- existing-sortie insertion: 0 (0.00%); production `_apply_move` "
        "始终 append 新 sortie",
        f"- simple/fresh single-customer sortie: {fresh_single_count:,} "
        f"({pct(fresh_single_count, total_drone_raw)})",
        f"- all single-customer: {single_count:,} "
        f"({pct(single_count, total_drone_raw)})",
        f"- multi-customer: {multi_count:,} "
        f"({pct(multi_count, total_drone_raw)})",
        f"- relaunch/existing-drone identity: {relaunch_count:,} "
        f"({pct(relaunch_count, total_drone_raw)})",
        f"- historical carrier-transfer launch: {historical_transfer_count:,} "
        f"({pct(historical_transfer_count, total_drone_raw)})",
        f"- linked/carrier-transfer union: {transfer_union_count:,} "
        f"({pct(transfer_union_count, total_drone_raw)})",
        "",
        "互斥交叉分类（same/cross × single/multi × fresh/relaunch）总和"
        f"精确等于 {sum(mutually_exclusive.values()):,}：",
        "",
    ]
    for name, count in mutually_exclusive.most_common():
        report.append(
            f"- {name}: {count:,} ({pct(count, total_drone_raw)})"
        )

    report.extend(
        [
            "",
            "## C. Multiplication root cause",
            "",
            *representative_lines("普通规模（P25附近）", ordinary),
            *representative_lines("median附近", median_row),
            *representative_lines("最大customer-revision", maximum),
            "最大的乘法来源按潜在压缩规模排序：",
            "",
            f"1. launch×recovery 微观位置枚举：若仅按 "
            "`customer tuple × drone × launch van × recovery van` "
            f"保留一个内部代表，描述符为 {len(position_groups):,}，"
            f"当前额外展开 {total_drone_raw - len(position_groups):,} "
            f"({pct(total_drone_raw - len(position_groups), total_drone_raw)})。"
            "这是潜力估计，不是已证明可删项。",
            f"2. multi-customer tuple：覆盖 {multi_count:,} "
            f"({pct(multi_count, total_drone_raw)}) 个 raw descriptor。",
            f"3. cross-van 笛卡尔积：覆盖 {cross_count:,} "
            f"({pct(cross_count, total_drone_raw)}) 个 raw descriptor。",
            f"4. homogeneous-drone identity 展开：在相同初始 carrier 与"
            f"既有 sortie history 下归一化后为 {len(symmetry_identities):,}，"
            f"可识别 {len(move_identities) - len(symmetry_identities):,} "
            "个对称标签副本。",
            f"5. relaunch variants：覆盖 {relaunch_count:,} "
            f"({pct(relaunch_count, total_drone_raw)})。",
            "",
            "若只能优先减少一个维度，**最高影响的是 launch/recovery "
            "微观位置笛卡尔积**；但它属于论文语义待决的结构压缩。"
            "当前最安全的先手是精确重复与真正同状态 homogeneous-drone "
            "对称归并。",
            "",
            "## D. Duplicate / symmetry audit",
            "",
            f"- raw drone descriptors: {total_drone_raw:,}",
            f"- unique complete move identities: {len(move_identities):,}",
            f"- exact duplicate descriptors: "
            f"{total_drone_raw - len(move_identities):,}",
            f"- symmetry-normalized business candidates: "
            f"{len(symmetry_identities):,}",
            f"- symmetric drone-label duplicates: "
            f"{len(move_identities) - len(symmetry_identities):,}",
            f"- drone-ID-agnostic structures: {len(structural_identities):,}",
            f"- potential label structures merged when all drone IDs are ignored: "
            f"{len(move_identities) - len(structural_identities):,}",
            f"- position-index-collapsed physical candidates: "
            f"{len(physical_identities):,}",
            f"- potential position-index duplicates: "
            f"{len(move_identities) - len(physical_identities):,}",
            "",
            "完整 identity 下的重复可以直接判断；symmetry-normalized 只归并"
            "初始 carrier 与既有 sortie history 完全相同的同质 drone。"
            "忽略全部 drone ID 或 position index 的数字仅是结构潜力上界，"
            "不能直接当作安全删除量。",
            "",
            "## E. Paper evidence",
            "",
            "| Dimension | Status | Evidence |",
            "| --- | --- | --- |",
            "| all feasible insertion strategies | EXPLICIT IN PAPER | "
            "PDF p.17, Eq. (94), Ω(i) is the set of all feasible insertion "
            "strategies; Regret uses smallest and second-smallest values. |",
            "| van and drone alternatives | STRONGLY IMPLIED | p.17 Global "
            "repair evaluates positions on existing van routes and feasible drone "
            "sub-routes; the model permits either service mode. |",
            "| every physical drone identity | NOT SPECIFIED | The mathematical "
            "model indexes drones, but the repair text never says every symmetric "
            "ID must be a distinct Regret candidate. |",
            "| every launch × recovery micro-position | NOT SPECIFIED | p.17 "
            "does not define Ω(i)'s internal enumeration granularity. |",
            "| cross-van strategies | STRONGLY IMPLIED | p.7–8 explicitly permits "
            "recovery by a different van; exhaustive Cartesian enumeration is not "
            "specified. |",
            "| existing-sortie insertion positions | NOT SPECIFIED | Repair text "
            "mentions feasible drone sub-routes but no exhaustive insertion rule; "
            "current generator performs zero such insertions. |",
            "| multi-customer sorties | STRONGLY IMPLIED | p.7 permits a drone to "
            "serve multiple customers per flight; neither full combination "
            "enumeration nor the current greedy tuple extension is specified. |",
            "| every relaunch combination | NOT SPECIFIED | Repeated deployment is "
            "compatible with the model, but repair enumeration is undefined. |",
            "| current exhaustive descriptor Cartesian product | CURRENT "
            "ENGINEERING EXTENSION | It follows the Python loop design, not an "
            "explicit paper algorithm. |",
            "",
            "Conclusion: the paper **does not explicitly require** the current "
            "exhaustive descriptor-level Cartesian product. It requires the first "
            "and second best feasible insertion strategies, while leaving the "
            "representation and safe equivalence classes of Ω(i) unclear.",
            "",
            "## F. “Insertion position” interpretation",
            "",
            "- Interpretation A evidence: Ω(i) contains all feasible strategies, "
            "and the model explicitly represents drone/arc/vehicle decisions.",
            "- Interpretation A limitation: the repair section never expands one "
            "strategy into every drone label and every launch/recovery index tuple.",
            "- Interpretation B evidence: p.17 speaks in solution-level insertion "
            "strategies and optimal insertion, not internal generator descriptors.",
            "- Interpretation B limitation: keeping only one result per coarse "
            "structure can delete the global second-best strategy required by "
            "Regret-2.",
            "- Recommended interpretation: **Interpretation C — distinct "
            "solution-level strategies after quotienting proven exact symmetries; "
            "for any broader structural group retain at least the group's best two "
            "and require a new paper-mode contract.**",
            "- confidence: MEDIUM. The paper is explicit about top-2 strategy "
            "semantics but ambiguous about Ω(i) construction granularity.",
            "",
            "## G. Structural compression simulation",
            "",
            "该模拟在已有 Full exact objective 上离线进行；组内 best-1/best-2 "
            "是 oracle 分析，不是可直接实现的 cheap pruning。",
            "",
            "| Group | Keep | Full | Retained | Reduction | First | Second | "
            "Selected customer | Selected move |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for row in compression_rows:
        report.append(
            f"| {row['grouping']} | {row['keep_per_group']} | "
            f"{row['full_candidates']:,} | {row['retained_candidates']:,} | "
            f"{row['reduction_ratio']:.2%} | {row['first_recall']:.2%} | "
            f"{row['second_recall']:.2%} | "
            f"{row['selected_customer_match']:.2%} | "
            f"{row['selected_move_match']:.2%} |"
        )
    report.extend(
        [
            "",
            "Grouping definitions:",
            "",
            "- A: customer × service mode × van（drone 使用 launch van）",
            "- B: customer × drone × launch van × recovery van",
            "- C: customer × same/cross × single/multi × fresh/relaunch",
            "- D: customer × customer tuple × launch van × recovery van × "
            "homogeneous-drone state-equivalence class",
            "",
            "## H. Raw-generation floor",
            "",
            f"- raw-only replay wall: {raw_pipeline['wall_seconds']:.6f} s",
            f"- replay returned hard-prefilter survivors: "
            f"{raw_pipeline['returned_moves']:,}",
            f"- unwrapped loop/bookkeeping exclusive estimate: "
            f"{raw_pipeline['unwrapped_loop_and_bookkeeping_seconds']:.6f} s",
            "",
            "| Component | Calls | Inclusive s | Exclusive s |",
            "| --- | ---: | ---: | ---: |",
        ]
    )
    for name, item in timer.items():
        report.append(
            f"| {name} | {int(item['calls']):,} | "
            f"{float(item['inclusive_seconds']):.6f} | "
            f"{float(item['exclusive_seconds']):.6f} |"
        )
    report.extend(
        [
            "",
            "计时包装会增加开销，因此 production-speed floor 采用 Stage 2G.2R "
            "未插桩归一化数据：candidate generation exclusive ≈2.011 s，"
            "hard prefilter inclusive ≈7.943 s，合计约 "
            f"**{known_floor:.3f} s**。即使 exact evaluation 完全免费，"
            "当前 32k raw pipeline 一次 Heavy Regret 仍约需 10 秒量级。",
            "",
            "## I. Paper runtime plausibility",
            "",
            "- Paper Table 4: 15 requests C-ALNS average 1.10 s.",
            "- Paper Table 5: 25 requests C-ALNS average 4.21 s; 50 requests "
            "average 56.34 s.",
            "- current repository: one 20-customer Heavy Regret alone has an "
            "approximately 9.954 s raw-generation/prefilter floor and 52.65 s "
            "Full total.",
            "- verdict: **EXTREMELY UNLIKELY** that the current exhaustive drone "
            "descriptor architecture, executed unchanged, can reproduce the "
            "paper's seconds-level 15/25-request runtimes.",
            "- primary reason: a single repair call expands 32,514 drone "
            "descriptors before exact scoring. CPU/language/hardware differences "
            "may contribute, but cannot be the sole engineering explanation.",
            "",
            "## J. Recommended next step",
            "",
            "1. Continue Top-K? Only as explicit fast/extended experiment; it does "
            "not answer paper-mode candidate semantics.",
            "2. Change drone candidate generation? Not in this audit. First define "
            "a new paper-mode Ω(i) contract.",
            "3. First dimension: safely remove exact duplicates and proven "
            "homogeneous-drone symmetry; highest-impact contract candidate is "
            "launch/recovery position compression with best-2 protection.",
            "4. Paper-mode safe? Exact duplicates/symmetries can be Class A after "
            "proof tests. Broader structural compression is not yet safe.",
            "5. New contract decision required? YES for structure-level Ω(i).",
            "6. Incremental Timing should wait until after the candidate-generation "
            "contract decision; otherwise it optimizes tens of thousands of "
            "possibly over-expanded candidates.",
            "",
            "### Proposal classes",
            "",
            "- Class A: exact descriptor dedup and fully proven homogeneous-drone "
            "symmetry breaking.",
            "- Class B — REQUIRES CONTRACT DECISION: per solution/service "
            "structure retain exact top-2, especially launch/recovery micro-position "
            "compression.",
            "- Class C: Top-K, sampling, beam and other heuristic approximation.",
            "",
            "## Final",
            "",
            "CANDIDATE EXPLOSION ROOT CAUSE = greedy-generated customer tuples "
            "followed by exhaustive tuple × launch-position × drone-ID × "
            "recovery-position Cartesian expansion, dominated by micro-position, "
            "multi-customer and cross-van variants.",
            "",
            "CURRENT EXHAUSTIVE DRONE ENUMERATION = ENGINEERING-OVEREXPANSION "
            "relative to explicit paper text; the exact replacement contract "
            "remains PAPER-AMBIGUOUS.",
            "",
            "NEXT TARGET = define a paper-mode solution-level Ω(i) equivalence and "
            "best-2 structural candidate contract, beginning with proven drone "
            "symmetry and launch/recovery position grouping.",
            "",
            "NO PRODUCTION CHANGE",
            "NO TEST CHANGE",
            "NO COMMIT",
            "",
            "## Semantic integrity",
            "",
            f"- Heavy objective: `{returned_objective}`",
            f"- Heavy fingerprint: `{returned_fingerprint}`",
            f"- Heavy selected customers: `{selected_customers}`",
            f"- Heavy feasible: `{returned_feasible}`",
            f"- Heavy trace digest: `{helpers.digest(trace)}`",
            "",
        ]
    )

    summary_path = OUTPUT_ROOT / "summary.md"
    summary_path.write_text("\n".join(report), encoding="utf-8")
    print(
        json.dumps(
            {
                "raw": total_raw,
                "van_raw": total_van_raw,
                "drone_raw": total_drone_raw,
                "exact": total_exact,
                "unique_move_identities": len(move_identities),
                "symmetry_candidates": len(symmetry_identities),
                "structural_candidates": len(structural_identities),
                "physical_candidates": len(physical_identities),
                "position_groups": len(position_groups),
                "same": same_count,
                "cross": cross_count,
                "single": single_count,
                "multi": multi_count,
                "relaunch": relaunch_count,
                "compression": compression_rows,
                "raw_pipeline_seconds": raw_pipeline["wall_seconds"],
                "known_uninstrumented_floor_seconds": known_floor,
                "summary": str(summary_path),
                "csv": str(csv_path),
            },
            ensure_ascii=False,
            indent=2,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
