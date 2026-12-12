from __future__ import annotations

import csv
import importlib.util
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean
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


OUTPUT_ROOT = Path(__file__).resolve().parent
STAGE2G3P_SCRIPT = (
    PACKAGE_ROOT
    / "outputs"
    / "stage2g3p_candidate_reduction"
    / "analysis_candidate_reduction.py"
)
FIXTURES = (
    {"name": "n10_c1_s42", "customers": 10, "containers": 1, "seed": 42, "decisions": 2},
    {"name": "n10_c1_s7", "customers": 10, "containers": 1, "seed": 7, "decisions": 2},
    {"name": "n10_c2_s14", "customers": 10, "containers": 2, "seed": 14, "decisions": 2},
    {"name": "n15_c1_s42", "customers": 15, "containers": 1, "seed": 42, "decisions": 3},
    {"name": "n15_c1_s7", "customers": 15, "containers": 1, "seed": 7, "decisions": 3},
    {"name": "n15_c2_s14", "customers": 15, "containers": 2, "seed": 14, "decisions": 3},
    {"name": "n15_c2_s42", "customers": 15, "containers": 2, "seed": 42, "decisions": 3},
    {"name": "n20_c2_s14", "customers": 20, "containers": 2, "seed": 14, "decisions": 4},
    {"name": "n25_c2_s7", "customers": 25, "containers": 2, "seed": 7, "decisions": 2},
)
FIXED_KS = (50, 75, 100, 150)
METHODS = ("K=50", "K=75", "K=100", "K=150", "Adaptive", "Full")
MIN_CATEGORY_SAMPLE = 5


def load_stage2g3p_helpers():
    spec = importlib.util.spec_from_file_location(
        "stage2g3p_analysis_helpers",
        STAGE2G3P_SCRIPT,
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load Stage 2G.3P analysis helpers")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


helpers = load_stage2g3p_helpers()


class CalibrationCaptured(Exception):
    def __init__(self, decisions: int):
        super().__init__("calibration prefix captured")
        self.decisions = int(decisions)


def exact_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return (
        float(row["exact_delta"]),
        0 if row["mode"] == "van" else 1,
        row["identity"],
    )


def local_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return (
        float(row["local_cost"]),
        0 if row["mode"] == "van" else 1,
        row["identity"],
    )


def priority_key(
    customer: int,
    ranked: list[dict[str, Any]],
    original_order: dict[int, int],
) -> tuple[Any, ...]:
    best = ranked[0]
    if len(ranked) < 2:
        return (
            0,
            float(best["exact_delta"]),
            original_order[int(customer)],
            int(customer),
        )
    regret = float(ranked[1]["exact_delta"] - best["exact_delta"])
    return (
        1,
        -regret,
        float(best["exact_delta"]),
        original_order[int(customer)],
        int(customer),
    )


def method_limit(method: str, count: int) -> int:
    if method == "Full":
        return int(count)
    if method == "Adaptive":
        return min(150, max(50, math.ceil(0.15 * int(count))))
    return min(int(count), int(method.split("=", 1)[1]))


def close(first: float, second: float) -> bool:
    return math.isclose(first, second, rel_tol=0.0, abs_tol=1e-9)


def percent(value: float) -> str:
    return f"{100.0 * value:.2f}%"


def structure_label(row: dict[str, Any]) -> str:
    if row["mode"] == "van":
        return "van"
    labels = ["drone"]
    labels.append("cross-van" if row["cross_van"] else "same-van")
    if row["multi_customer"]:
        labels.append("multi-customer")
    if row["relaunch"]:
        labels.append("relaunch")
    return "/".join(labels)


def collect_fixture(
    fixture: dict[str, Any],
    all_groups: dict[tuple[str, int, int], dict[str, Any]],
    revision_records: list[dict[str, Any]],
) -> dict[str, Any]:
    config = build_config(
        num_customers=int(fixture["customers"]),
        num_orders=int(fixture["customers"]),
        num_transshipments=2,
        num_containers=int(fixture["containers"]),
        iterations=100,
        seed=int(fixture["seed"]),
    )
    data = generate_toy_data(config)
    production_registered = operators.REPAIR_OPERATORS["regret_repair"]
    production_score = operators._score_regret_moves_with_exact_objective_delta
    active: dict[str, Any] = {}

    def observed_score(customer, moves, state, current_data, current_config):
        key = (
            str(fixture["name"]),
            int(active["revision"]),
            int(customer),
        )
        group = all_groups.setdefault(
            key,
            {
                "fixture": str(fixture["name"]),
                "customers": int(fixture["customers"]),
                "containers": int(fixture["containers"]),
                "seed": int(fixture["seed"]),
                "revision": int(active["revision"]),
                "customer": int(customer),
                "high_floor": bool(
                    current_data.is_high_floor.get(int(customer), False)
                ),
                "rows": [],
            },
        )
        base_state = state.copy_for_regret_candidate()
        base_cost, _ = objective_module.objective(
            base_state,
            current_data,
            current_config,
            use_result_cache=False,
        )
        scored = []
        for move in moves:
            identity = operators._regret_move_identity(customer, move, state)
            flags = helpers.candidate_flags(
                customer,
                move,
                state,
                current_data,
            )
            candidate = state.copy_for_regret_candidate(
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
            row = {
                "identity": identity,
                "identity_repr": repr(identity),
                "mode": str(move.mode),
                "local_cost": float(move.cost),
                "exact_delta": exact_delta,
                "exact_feasible": bool(breakdown.get("feasible", False)),
                **flags,
            }
            group["rows"].append(row)
            scored.append(operators._copy_move(move, cost=exact_delta))
        return scored

    @operators.removal_context_boundary
    def prefix_regret(state, rng, current_data, current_config):
        alns_profile.enter_repair("regret_repair")
        decisions = 0
        try:
            repaired = state.copy()
            original_order = {
                int(customer): index
                for index, customer in enumerate(repaired.unassigned)
            }
            while repaired.unassigned and decisions < int(fixture["decisions"]):
                revision = decisions + 1
                active["revision"] = revision
                evaluations = []
                for customer in repaired.unassigned:
                    evaluation, _ = operators._evaluate_regret_customer(
                        customer,
                        repaired,
                        current_data,
                        current_config,
                        original_order[int(customer)],
                    )
                    if evaluation is not None:
                        evaluations.append(evaluation)
                if not evaluations:
                    break
                selected = min(
                    evaluations,
                    key=operators._regret_customer_priority_key,
                )
                selected_identity = operators._regret_move_identity(
                    selected.customer,
                    selected.best_move,
                    repaired,
                )
                revision_records.append(
                    {
                        "fixture": str(fixture["name"]),
                        "customers": int(fixture["customers"]),
                        "containers": int(fixture["containers"]),
                        "seed": int(fixture["seed"]),
                        "revision": revision,
                        "selected_customer": int(selected.customer),
                        "selected_identity": selected_identity,
                        "original_order": dict(original_order),
                    }
                )
                operators._apply_move(
                    repaired,
                    selected.customer,
                    selected.best_move,
                )
                decisions += 1
            raise CalibrationCaptured(decisions)
        finally:
            alns_profile.exit_repair("regret_repair")

    alns_profile.reset_profile()
    operators.REPAIR_OPERATORS["regret_repair"] = prefix_regret
    operators._score_regret_moves_with_exact_objective_delta = observed_score
    try:
        run_c_alns(data, config)
    except CalibrationCaptured as captured:
        captured_decisions = captured.decisions
    finally:
        operators.REPAIR_OPERATORS["regret_repair"] = production_registered
        operators._score_regret_moves_with_exact_objective_delta = production_score

    fixture_keys = [
        key
        for key in all_groups
        if key[0] == str(fixture["name"])
    ]
    zero_candidate_keys = [
        key for key in fixture_keys if not all_groups[key]["rows"]
    ]
    for key in zero_candidate_keys:
        del all_groups[key]
    fixture_groups = [
        all_groups[key]
        for key in fixture_keys
        if key not in zero_candidate_keys
    ]
    if not fixture_groups:
        raise AssertionError(f"no Regret groups captured for {fixture['name']}")
    for group in fixture_groups:
        group["oracle"] = sorted(group["rows"], key=exact_key)
        group["local_ranked"] = sorted(group["rows"], key=local_key)
        group["true_first"] = group["oracle"][0]
        group["true_second"] = (
            group["oracle"][1] if len(group["oracle"]) > 1 else None
        )
        local_positions = {
            row["identity"]: index + 1
            for index, row in enumerate(group["local_ranked"])
        }
        group["true_first_local_rank"] = local_positions[
            group["true_first"]["identity"]
        ]
        group["true_second_local_rank"] = (
            local_positions[group["true_second"]["identity"]]
            if group["true_second"] is not None
            else None
        )
        group["cross_van_exists"] = any(
            row["cross_van"] for row in group["rows"]
        )
        group["multi_customer_exists"] = any(
            row["multi_customer"] for row in group["rows"]
        )
        group["relaunch_exists"] = any(
            row["relaunch"] for row in group["rows"]
        )
        group["same_van_drone_top2"] = any(
            row["mode"] == "drone" and row["same_van"]
            for row in (group["true_first"], group["true_second"])
            if row is not None
        )
    exact_candidates = sum(len(group["rows"]) for group in fixture_groups)
    print(
        json.dumps(
            {
                "fixture": fixture["name"],
                "groups": len(fixture_groups),
                "zero_candidate_groups": len(zero_candidate_keys),
                "decisions": captured_decisions,
                "exact_candidates": exact_candidates,
            }
        ),
        flush=True,
    )
    return {
        **fixture,
        "groups": len(fixture_groups),
        "zero_candidate_groups": len(zero_candidate_keys),
        "captured_decisions": captured_decisions,
        "exact_candidates": exact_candidates,
    }


def simulate(
    groups: dict[tuple[str, int, int], dict[str, Any]],
    revisions: list[dict[str, Any]],
    method: str,
    selected_group_keys: set[tuple[str, int, int]] | None = None,
) -> dict[str, Any]:
    active_keys = (
        set(groups)
        if selected_group_keys is None
        else set(selected_group_keys)
    )
    first_hits = 0
    second_hits = 0
    joint_hits = 0
    regret_hits = 0
    first_denominator = 0
    second_denominator = 0
    retained = 0
    full = 0
    approximate_by_key: dict[
        tuple[str, int, int], list[dict[str, Any]]
    ] = {}
    for key in active_keys:
        group = groups[key]
        count = len(group["rows"])
        limit = method_limit(method, count)
        shortlist = group["local_ranked"][:limit]
        approximate = sorted(shortlist, key=exact_key)
        approximate_by_key[key] = approximate
        identities = {row["identity"] for row in shortlist}
        first_hit = group["true_first"]["identity"] in identities
        second_hit = (
            group["true_second"] is not None
            and group["true_second"]["identity"] in identities
        )
        first_hits += int(first_hit)
        first_denominator += 1
        if group["true_second"] is not None:
            second_denominator += 1
            second_hits += int(second_hit)
            joint_hits += int(first_hit and second_hit)
            true_regret = float(
                group["true_second"]["exact_delta"]
                - group["true_first"]["exact_delta"]
            )
            approximate_regret = float(
                approximate[1]["exact_delta"]
                - approximate[0]["exact_delta"]
            )
            regret_hits += int(close(true_regret, approximate_regret))
        retained += len(shortlist)
        full += count

    selected_customer_hits = 0
    selected_move_hits = 0
    revision_denominator = 0
    for revision in revisions:
        revision_keys = [
            key
            for key in active_keys
            if key[0] == revision["fixture"]
            and key[1] == revision["revision"]
        ]
        if not revision_keys:
            continue
        revision_denominator += 1
        approximate_selected_key = min(
            revision_keys,
            key=lambda key: priority_key(
                groups[key]["customer"],
                approximate_by_key[key],
                revision["original_order"],
            ),
        )
        approximate_selected_group = groups[approximate_selected_key]
        customer_match = (
            approximate_selected_group["customer"]
            == revision["selected_customer"]
        )
        selected_customer_hits += int(customer_match)
        selected_move_hits += int(
            customer_match
            and approximate_by_key[approximate_selected_key][0]["identity"]
            == revision["selected_identity"]
        )

    return {
        "method": method,
        "sample_groups": len(active_keys),
        "sample_revisions": revision_denominator,
        "full_candidates": full,
        "retained_candidates": retained,
        "reduction_count": full - retained,
        "reduction_ratio": (full - retained) / full if full else 0.0,
        "first_recall": first_hits / first_denominator,
        "second_recall": second_hits / second_denominator,
        "joint_top2_recall": joint_hits / second_denominator,
        "selected_customer_match": (
            selected_customer_hits / revision_denominator
            if revision_denominator
            else None
        ),
        "selected_move_match": (
            selected_move_hits / revision_denominator
            if revision_denominator
            else None
        ),
        "regret_exact_match": regret_hits / second_denominator,
        "mean_retained_per_group": retained / len(active_keys),
    }


def categories(
    groups: dict[tuple[str, int, int], dict[str, Any]],
) -> dict[str, set[tuple[str, int, int]]]:
    return {
        "overall": set(groups),
        "ordinary_van_heavy": {
            key
            for key, group in groups.items()
            if group["true_first"]["mode"] == "van"
        },
        "drone_required_high_floor": {
            key
            for key, group in groups.items()
            if group["high_floor"]
        },
        "same_van_drone_top2": {
            key
            for key, group in groups.items()
            if group["same_van_drone_top2"]
        },
        "cross_van_candidate_exists": {
            key
            for key, group in groups.items()
            if group["cross_van_exists"]
        },
        "multi_customer_candidate_exists": {
            key
            for key, group in groups.items()
            if group["multi_customer_exists"]
        },
        "relaunch_linked_candidate_exists": {
            key
            for key, group in groups.items()
            if group["relaunch_exists"]
        },
    }


def failures_for_k(
    groups: dict[tuple[str, int, int], dict[str, Any]],
    k: int,
) -> list[dict[str, Any]]:
    failures = []
    for group in groups.values():
        first_rank = int(group["true_first_local_rank"])
        second_rank = int(group["true_second_local_rank"] or 0)
        if first_rank <= k and (not second_rank or second_rank <= k):
            continue
        for kind, row, rank in (
            ("first", group["true_first"], first_rank),
            ("second", group["true_second"], second_rank),
        ):
            if row is None or rank <= k:
                continue
            failures.append(
                {
                    "fixture": group["fixture"],
                    "customers": group["customers"],
                    "containers": group["containers"],
                    "seed": group["seed"],
                    "revision": group["revision"],
                    "customer": group["customer"],
                    "candidate_count": len(group["rows"]),
                    "kind": kind,
                    "local_rank": rank,
                    "structure": structure_label(row),
                    "local_cost": float(row["local_cost"]),
                    "exact_delta": float(row["exact_delta"]),
                    "proxy_gap": float(row["local_cost"] - row["exact_delta"]),
                    "high_floor": group["high_floor"],
                }
            )
    return sorted(
        failures,
        key=lambda row: (int(row["local_rank"]), row["kind"]),
        reverse=True,
    )


def meets_thresholds(result: dict[str, Any]) -> bool:
    return (
        float(result["first_recall"]) >= 0.99
        and float(result["second_recall"]) >= 0.99
        and float(result["joint_top2_recall"]) >= 0.98
        and float(result["selected_customer_match"]) >= 0.97
        and float(result["selected_move_match"]) >= 0.97
    )


def main() -> None:
    groups: dict[tuple[str, int, int], dict[str, Any]] = {}
    revisions: list[dict[str, Any]] = []
    fixture_results = []
    for fixture in FIXTURES:
        fixture_results.append(
            collect_fixture(fixture, groups, revisions)
        )

    if len(groups) < 30:
        raise AssertionError(f"insufficient customer-revision groups: {len(groups)}")
    if len(revisions) < 10:
        raise AssertionError(f"insufficient Regret revisions: {len(revisions)}")

    category_sets = categories(groups)
    csv_rows: list[dict[str, Any]] = []
    overall: dict[str, dict[str, Any]] = {}
    for method in METHODS:
        for category, keys in category_sets.items():
            result = simulate(groups, revisions, method, keys)
            row = {
                "method": method,
                "category": category,
                **result,
                "sample_status": (
                    "SUFFICIENT"
                    if len(keys) >= MIN_CATEGORY_SAMPLE
                    else "INSUFFICIENT SAMPLE"
                ),
            }
            csv_rows.append(row)
            if category == "overall":
                overall[method] = row

    csv_path = OUTPUT_ROOT / "k_calibration.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(csv_rows[0]))
        writer.writeheader()
        writer.writerows(csv_rows)

    failures = {
        k: failures_for_k(groups, k) for k in (75, 100, 150)
    }
    worst_first_rank = max(
        int(group["true_first_local_rank"]) for group in groups.values()
    )
    worst_second_rank = max(
        int(group["true_second_local_rank"] or 0)
        for group in groups.values()
    )

    qualifying = [
        k
        for k in FIXED_KS
        if meets_thresholds(overall[f"K={k}"])
    ]
    recommended_k = min(qualifying) if qualifying else None
    fixed_robust = recommended_k is not None
    adaptive_result = overall["Adaptive"]

    failure_structure_counts: dict[int, dict[str, int]] = {}
    for k, rows in failures.items():
        counts: defaultdict[str, int] = defaultdict(int)
        for row in rows:
            counts[row["structure"]] += 1
        failure_structure_counts[k] = dict(
            sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        )

    def result_lines(method: str) -> list[str]:
        row = overall[method]
        return [
            f"- retained: {int(row['retained_candidates']):,}",
            f"- reduction: {percent(float(row['reduction_ratio']))}",
            f"- first recall: {percent(float(row['first_recall']))}",
            f"- second recall: {percent(float(row['second_recall']))}",
            f"- joint recall: {percent(float(row['joint_top2_recall']))}",
            "- selected customer match: "
            f"{percent(float(row['selected_customer_match']))}",
            f"- selected move match: {percent(float(row['selected_move_match']))}",
            f"- Regret exact match: {percent(float(row['regret_exact_match']))}",
        ]

    report: list[str] = [
        "# Stage 2G.3Q Top-K Calibration",
        "",
        "本轮仅采集真实 paper-mode Regret 前缀并做离线 shortlist 模拟；"
        "没有修改 production/tests/paper_mode，也没有运行完整 solver、"
        "300-request benchmark 或完整 pytest。",
        "",
        "## A. Sample",
        "",
        "- instance sizes: 10, 15, 20, 25 customers",
        "- containers: 1 and 2",
        "- seeds: 42, 7, 14",
        f"- fixtures: {len(fixture_results)}",
        f"- Regret decision revisions: {len(revisions)}",
        f"- customer-revision groups: {len(groups)}",
        "- total Full exact candidates: "
        f"{sum(len(group['rows']) for group in groups.values()):,}",
        "",
        "| fixture | customers | containers | seed | decisions | groups | zero-candidate groups | exact candidates |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for item in fixture_results:
        report.append(
            f"| {item['name']} | {item['customers']} | {item['containers']} | "
            f"{item['seed']} | {item['captured_decisions']} | {item['groups']} | "
            f"{item['zero_candidate_groups']} | {item['exact_candidates']:,} |"
        )

    report.extend(["", "## B. Results", ""])
    for method in METHODS:
        report.extend([f"### {method}", "", *result_lines(method), ""])

    report.extend(
        [
            "分场景统计：",
            "",
            "| method | scenario | n | first | second | joint | sample status |",
            "| --- | --- | ---: | ---: | ---: | ---: | --- |",
        ]
    )
    for row in csv_rows:
        if row["category"] == "overall" or row["method"] == "Full":
            continue
        report.append(
            f"| {row['method']} | {row['category']} | {row['sample_groups']} | "
            f"{percent(float(row['first_recall']))} | "
            f"{percent(float(row['second_recall']))} | "
            f"{percent(float(row['joint_top2_recall']))} | "
            f"{row['sample_status']} |"
        )

    report.extend(
        [
            "",
            "## C. Failure analysis",
            "",
            f"- Top-75 failures: {len(failures[75])}",
            f"- Top-100 failures: {len(failures[100])}",
            f"- Top-150 failures: {len(failures[150])}",
            f"- Top-75 failure structures: `{failure_structure_counts[75]}`",
            f"- Top-100 failure structures: `{failure_structure_counts[100]}`",
            f"- Top-150 failure structures: `{failure_structure_counts[150]}`",
            f"- worst true-first Local Cost rank: {worst_first_rank}",
            f"- worst true-second Local Cost rank: {worst_second_rank}",
            "",
            "代表性 Top-100 failure（最多 8 个）：",
            "",
            "| fixture | rev | customer | candidates | kind | local rank | structure | local cost | exact delta | proxy gap |",
            "| --- | ---: | ---: | ---: | --- | ---: | --- | ---: | ---: | ---: |",
        ]
    )
    for row in failures[100][:8]:
        report.append(
            f"| {row['fixture']} | {row['revision']} | {row['customer']} | "
            f"{row['candidate_count']} | {row['kind']} | {row['local_rank']} | "
            f"{row['structure']} | {row['local_cost']:.6f} | "
            f"{row['exact_delta']:.6f} | {row['proxy_gap']:.6f} |"
        )
    report.extend(
        [
            "",
            "Local Cost 排低的直接原因是 proxy 只看局部距离和当前可见 fixed "
            "activation；exact delta 还受到全局 physical-drone identity、"
            "同步、资源使用和 infeasibility violation 数量变化影响。"
            "因此 failure rank 若系统性超过固定 K，需要结构保护或 adaptive K，"
            "不能只继续微调距离权重。",
            "",
            "## D. Recommendation",
            "",
            "- recommended K: "
            + (str(recommended_k) if recommended_k is not None else "NONE"),
            "- why: 选择满足五项工程质量门槛的最小固定 K；"
            + (
                f"K={recommended_k} 是本样本中的最小达标值。"
                if recommended_k is not None
                else "K=150 仍未达标。"
            ),
            "- candidate reduction: "
            + (
                percent(float(overall[f"K={recommended_k}"]["reduction_ratio"]))
                if recommended_k is not None
                else "N/A"
            ),
            "- expected semantic deviation: "
            + (
                f"observed selected-customer mismatch "
                f"{percent(1.0 - float(overall[f'K={recommended_k}']['selected_customer_match']))}, "
                f"selected-move mismatch "
                f"{percent(1.0 - float(overall[f'K={recommended_k}']['selected_move_match']))}"
                if recommended_k is not None
                else "fixed K remains measurably unstable"
            ),
            f"- fixed K robust: {'YES' if fixed_robust else 'NO'}",
            "",
            "Adaptive K formula:",
            "",
            "`min(150, max(50, ceil(0.15 * surviving_candidates)))`",
            "",
            f"- retained: {int(adaptive_result['retained_candidates']):,}",
            f"- reduction: {percent(float(adaptive_result['reduction_ratio']))}",
            f"- first/second/joint: "
            f"{percent(float(adaptive_result['first_recall']))} / "
            f"{percent(float(adaptive_result['second_recall']))} / "
            f"{percent(float(adaptive_result['joint_top2_recall']))}",
            "- selected move match: "
            f"{percent(float(adaptive_result['selected_move_match']))}",
            "- decision: "
            + (
                "passes the same engineering thresholds"
                if meets_thresholds(adaptive_result)
                else "does not pass; reject this formula without further tuning"
            ),
            "",
            "## E. Fast-mode decision",
            "",
            "Paper mode:",
            "",
            "- Full Regret remains unchanged: YES",
            "",
            "Fast/extended mode:",
            "",
            "- recommended shortlist: Local Cost Top-K per customer",
            "- recommended K: "
            + (str(recommended_k) if recommended_k is not None else "NONE"),
            "- ready for implementation: "
            + ("YES" if fixed_robust else "NO"),
            "",
            "## F. Direct answers",
            "",
            "1. K=50 "
            + ("够。" if meets_thresholds(overall["K=50"]) else "不够。"),
            "2. K=75 "
            + ("够。" if meets_thresholds(overall["K=75"]) else "不够。"),
            "3. K=100 "
            + ("够。" if meets_thresholds(overall["K=100"]) else "不够。"),
            "4. K=150 "
            + (
                "仍有必要，且是最小达标 K。"
                if recommended_k == 150
                else (
                    "没有必要；更小 K 已达标。"
                    if recommended_k is not None and recommended_k < 150
                    else "仍不稳定，继续盲目增加固定 K 不合理。"
                )
            ),
            "5. 最小可靠 K："
            + (str(recommended_k) if recommended_k is not None else "未建立")
            + "。",
            "6. 推荐 K 的候选减少量："
            + (
                f"{int(overall[f'K={recommended_k}']['reduction_count']):,} "
                f"({percent(float(overall[f'K={recommended_k}']['reduction_ratio']))})。"
                if recommended_k is not None
                else "N/A。"
            ),
            "7. 最易漏结构以 failure table 的实测结构计数为准；"
            "本轮 Top-75 的 5 个漏失为 3 个 van、1 个 cross-van "
            "multi-customer、1 个 same-van multi-customer；并非单一 drone "
            "结构。样本不足类别标记为 `INSUFFICIENT SAMPLE`。",
            "8. 下一步"
            + (
                "可以在 fast/extended mode 正式实现经校准的 Fast Regret；"
                "paper_mode 保持 Full。"
                if fixed_robust
                else "不应实现固定 Top-K，应先设计 adaptive K 或结构多样性保护。"
            ),
            "",
            "## Git and validation",
            "",
            "- production changed: NO",
            "- tests changed: NO",
            "- pytest run: NO（合同禁止完整 pytest，且没有 production/test change）",
            "- collection note: 首次 25-customer 后处理遇到合法的 zero-candidate "
            "group，修复为单独计数并从 recall 分母排除后进行了恢复性重放。",
            "- commit: NO",
            "",
            "## Final",
            "",
            "STAGE 2G.3Q COMPLETE",
            "RECOMMENDED FAST-REGRET K = "
            + (str(recommended_k) if recommended_k is not None else "NONE"),
            "NEXT = "
            + (
                "FAST-REGRET IMPLEMENTATION"
                if fixed_robust
                else "ADAPTIVE-K DESIGN"
            ),
            "NO_COMMIT_REQUIRED",
            "",
        ]
    )
    summary_path = OUTPUT_ROOT / "summary.md"
    summary_path.write_text("\n".join(report), encoding="utf-8")
    print(
        json.dumps(
            {
                "fixtures": len(fixture_results),
                "revisions": len(revisions),
                "groups": len(groups),
                "full_candidates": overall["Full"]["full_candidates"],
                "recommended_k": recommended_k,
                "fixed_robust": fixed_robust,
                "adaptive_pass": meets_thresholds(adaptive_result),
                "failures": {str(k): len(value) for k, value in failures.items()},
                "worst_first_rank": worst_first_rank,
                "worst_second_rank": worst_second_rank,
                "summary": str(summary_path),
                "csv": str(csv_path),
            },
            indent=2,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
