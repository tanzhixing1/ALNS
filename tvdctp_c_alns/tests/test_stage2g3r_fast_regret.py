from __future__ import annotations

import sys

import numpy as np
import pytest

import main
import operators
from config import RegretCandidateMode, build_config
from dataset_loader import generate_toy_data
from initial_solution import initial_solution
from objective import objective
from operator_modes import ConfigurationError, OperatorMode


def _fast_config(*, top_k: int = 100):
    return build_config(
        operator_mode=OperatorMode.EXTENDED,
        regret_candidate_mode=RegretCandidateMode.TOPK,
        regret_top_k=top_k,
    )


def _moves(count: int, *, prefix: str = "van"):
    return [
        operators.InsertionMove(
            mode="van",
            cost=float(index),
            index=1,
            van_id=f"{prefix}_{index:03d}",
        )
        for index in range(count)
    ]


def _identity_by_van_id(_customer, move, _state):
    return (str(move.van_id),)


def test_default_and_paper_mode_protect_full_true_regret() -> None:
    default = build_config()
    explicit_paper = build_config(
        operator_mode=OperatorMode.PAPER,
        regret_candidate_mode=RegretCandidateMode.FULL,
    )
    explicit_extended_full = build_config(
        operator_mode=OperatorMode.EXTENDED,
    )

    assert default.alns.operator_mode is OperatorMode.PAPER
    assert default.alns.regret_candidate_mode is RegretCandidateMode.FULL
    assert default.alns.regret_top_k == 100
    assert explicit_paper.alns.regret_candidate_mode is RegretCandidateMode.FULL
    assert (
        explicit_extended_full.alns.regret_candidate_mode
        is RegretCandidateMode.FULL
    )

    with pytest.raises(ConfigurationError, match="paper_mode requires Full"):
        build_config(
            operator_mode=OperatorMode.PAPER,
            regret_candidate_mode=RegretCandidateMode.TOPK,
        )


def test_fast_regret_requires_explicit_extended_opt_in(monkeypatch) -> None:
    fast = _fast_config()
    assert fast.alns.operator_mode is OperatorMode.EXTENDED
    assert fast.alns.regret_candidate_mode is RegretCandidateMode.TOPK
    assert fast.alns.regret_top_k == 100

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "main.py",
            "--operator-mode",
            "extended_mode",
            "--regret-candidate-mode",
            "topk",
            "--regret-top-k",
            "100",
        ],
    )
    args = main.parse_args()
    assert args.operator_mode == "extended_mode"
    assert args.regret_candidate_mode == "topk"
    assert args.regret_top_k == 100


@pytest.mark.parametrize(
    ("candidate_count", "expected"),
    [(99, 99), (100, 100), (101, 100)],
)
def test_topk_boundary_retains_99_100_and_truncates_101(
    monkeypatch,
    candidate_count,
    expected,
) -> None:
    monkeypatch.setattr(
        operators,
        "_regret_move_identity",
        _identity_by_van_id,
    )
    moves = _moves(candidate_count)
    shortlisted = operators._shortlist_regret_moves(
        5,
        moves,
        object(),
        _fast_config(),
    )

    assert len(shortlisted) == expected
    if candidate_count <= 100:
        assert shortlisted is moves
    else:
        assert [move.cost for move in shortlisted] == list(
            map(float, range(100))
        )


def test_topk_is_per_customer_not_global(monkeypatch) -> None:
    monkeypatch.setattr(
        operators,
        "_regret_move_identity",
        _identity_by_van_id,
    )
    config = _fast_config()
    first = operators._shortlist_regret_moves(
        5,
        _moves(101, prefix="first"),
        object(),
        config,
    )
    second = operators._shortlist_regret_moves(
        6,
        _moves(101, prefix="second"),
        object(),
        config,
    )

    assert len(first) == 100
    assert len(second) == 100
    assert len(first) + len(second) == 200


def test_equal_local_cost_uses_stable_identity_tie_break(monkeypatch) -> None:
    monkeypatch.setattr(
        operators,
        "_regret_move_identity",
        _identity_by_van_id,
    )
    moves = _moves(101)
    for move in moves:
        move.cost = 1.0
    moves.reverse()

    first = operators._shortlist_regret_moves(
        5,
        moves,
        object(),
        _fast_config(),
    )
    second = operators._shortlist_regret_moves(
        5,
        moves,
        object(),
        _fast_config(),
    )

    expected_ids = [f"van_{index:03d}" for index in range(100)]
    assert [move.van_id for move in first] == expected_ids
    assert [move.van_id for move in second] == expected_ids


def test_full_mode_preserves_candidate_object_and_order(monkeypatch) -> None:
    monkeypatch.setattr(
        operators,
        "_regret_move_identity",
        lambda *_args: pytest.fail("Full mode attempted shortlist ranking"),
    )
    moves = list(reversed(_moves(101)))
    shortlisted = operators._shortlist_regret_moves(
        5,
        moves,
        object(),
        build_config(),
    )

    assert shortlisted is moves


def _calibrated_fixture():
    full_config = build_config(
        num_customers=15,
        num_orders=15,
        num_containers=2,
        iterations=1,
        seed=14,
    )
    data = generate_toy_data(full_config)
    state = initial_solution(data, full_config)
    removed = (state.get_van_customers() + state.get_drone_customers())[:3]
    for customer in removed:
        operators._remove_customer(state, customer)
    fast_config = build_config(
        num_customers=15,
        num_orders=15,
        num_containers=2,
        iterations=1,
        seed=14,
        operator_mode=OperatorMode.EXTENDED,
        regret_candidate_mode=RegretCandidateMode.TOPK,
        regret_top_k=100,
    )
    return full_config, fast_config, data, state


def _semantic_trace(rows):
    return [
        (
            row["round"],
            row["customer_id"],
            row["unique_candidate_count"],
            row["best_move_identity"],
            row["best_delta"],
            row["second_move_identity"],
            row["second_delta"],
            row["regret"],
            row["selected_customer"],
        )
        for row in rows
    ]


def test_calibrated_top100_matches_full_first_second_and_decision() -> None:
    full_config, fast_config, data, state = _calibrated_fixture()
    runs = []
    for config in (full_config, fast_config):
        trace = []
        rng = np.random.default_rng(2026)
        rng_before = repr(rng.bit_generator.state)
        repaired = operators.regret_repair(
            state,
            rng,
            data,
            config,
            trace_collector=trace.append,
        )
        runs.append(
            {
                "trace": trace,
                "semantic_trace": _semantic_trace(trace),
                "objective": objective(
                    repaired,
                    data,
                    config,
                    use_result_cache=False,
                )[0],
                "fingerprint": operators._state_business_fingerprint(repaired),
                "rng_before": rng_before,
                "rng_after": repr(rng.bit_generator.state),
            }
        )

    full, fast = runs
    assert max(row["unique_candidate_count"] for row in full["trace"]) == 311
    assert all("shortlist_candidate_count" not in row for row in full["trace"])
    assert max(row["shortlist_candidate_count"] for row in fast["trace"]) == 100
    assert full["semantic_trace"] == fast["semantic_trace"]
    assert full["objective"] == fast["objective"] == pytest.approx(
        21120.16475227849
    )
    assert full["fingerprint"] == fast["fingerprint"] == (
        "457794cb4e9ef5cd42939b743b575da4a792d884628b048d50c367dda550d2b9"
    )
    assert full["rng_before"] == full["rng_after"]
    assert fast["rng_before"] == fast["rng_after"]
