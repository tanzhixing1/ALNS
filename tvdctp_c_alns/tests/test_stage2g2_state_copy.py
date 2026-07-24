from __future__ import annotations

import copy

import pytest

import operators
from feasibility import check_solution_feasible
from objective import objective
from test_stage2c_regret2 import _cross_van_case


def _representative_moves():
    config, data, state, customer, _, _ = _cross_van_case()
    moves, _ = operators._enumerate_regret_moves(customer, state, data, config)
    van = next(move for move in moves if move.mode == "van")
    same_van = next(
        move
        for move in moves
        if move.mode == "drone"
        and move.sortie["launch_van_id"] == move.sortie["recovery_van_id"]
    )
    cross_van = next(
        move
        for move in moves
        if move.mode == "drone"
        and move.sortie["launch_van_id"] != move.sortie["recovery_van_id"]
    )
    return config, data, state, customer, (van, same_van, cross_van)


@pytest.mark.parametrize("move_index", [0, 1, 2], ids=["van", "same_van", "cross_van"])
def test_selective_candidate_matches_full_copy_oracle(move_index: int) -> None:
    config, data, state, customer, moves = _representative_moves()
    move = moves[move_index]
    base_signature = state.cache_signature()
    base_sorties = copy.deepcopy(state.drone_sorties)

    oracle = state.copy()
    optimized = state.copy_for_regret_candidate(
        mutable_van_id=move.van_id if move.mode == "van" else None
    )
    operators._apply_move(oracle, customer, operators._copy_move(move))
    operators._apply_move(optimized, customer, operators._copy_move(move))

    oracle_total, oracle_breakdown = objective(oracle, data, config)
    optimized_total, optimized_breakdown = objective(optimized, data, config)
    oracle_feasible, oracle_violations = check_solution_feasible(
        oracle, data, config
    )
    optimized_feasible, optimized_violations = check_solution_feasible(
        optimized, data, config
    )

    assert optimized.cache_signature() == oracle.cache_signature()
    assert optimized_total == oracle_total
    assert optimized_breakdown == oracle_breakdown
    assert optimized_feasible is oracle_feasible
    assert optimized_violations == oracle_violations
    assert optimized.timing == oracle.timing
    assert state.cache_signature() == base_signature
    assert state.drone_sorties == base_sorties


def test_selective_candidate_shares_only_read_only_business_structures() -> None:
    _, _, state, _, moves = _representative_moves()
    van_move = moves[0]
    candidate = state.copy_for_regret_candidate(mutable_van_id=van_move.van_id)

    assert candidate.tractor_routes is state.tractor_routes
    assert candidate.container_routes is state.container_routes
    assert candidate.order_assignment is state.order_assignment
    assert candidate.container_assignment is state.container_assignment
    assert candidate.van_routes is not state.van_routes
    assert candidate.van_routes[van_move.van_id] is not state.van_routes[van_move.van_id]
    assert candidate.drone_sorties is not state.drone_sorties
    assert candidate.service_mode is not state.service_mode
    assert candidate.unassigned is not state.unassigned
    assert candidate.metadata is not state.metadata
    assert candidate.timing is not state.timing
