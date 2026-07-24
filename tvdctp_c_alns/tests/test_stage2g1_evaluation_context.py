from __future__ import annotations

import gc
import weakref
from dataclasses import FrozenInstanceError

import pytest

import operators
import alns_profile
from config import build_config
from dataset_loader import generate_toy_data
from evaluation_context import (
    CandidateEvaluationSession,
    EvaluationContextError,
    build_evaluation_context,
)
from feasibility import check_solution_feasible
from initial_solution import initial_solution
from objective import objective


def _fixture():
    config = build_config(
        num_customers=6,
        num_orders=6,
        num_transshipments=2,
        num_containers=1,
        iterations=1,
        seed=42,
        warehouse_num_vans={3: 2, 4: 2},
        drones_per_van=2,
    )
    config.data.high_floor_ratio = 0.0
    data = generate_toy_data(config)
    data.is_high_floor = {customer: False for customer in data.customers}
    for customer in data.customers:
        data.time_windows[customer] = (0.0, 10_000.0)
    return config, data, initial_solution(data, config)


def _removed_customer_fixture():
    config, data, state = _fixture()
    customer = state.van_routes["van_0"][1]
    operators._remove_customer(state, customer)
    return config, data, state, customer


def _cross_van_fixture():
    config, data, state = _fixture()
    selected = state.selected_transshipment
    vans = [
        van_id
        for van_id, home in sorted(state.van_home.items())
        if int(home) == int(selected)
    ]
    launch_van, recovery_van = vans[:2]
    recovery_node, customer = data.customers[:2]
    remaining = [
        item for item in data.customers if item not in {recovery_node, customer}
    ]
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
    return config, data, state, customer, launch_van, recovery_van


def _materialized_candidates():
    config, data, state, customer = _removed_customer_fixture()
    van_move = operators._enumerate_feasible_van_moves(customer, state, data, config)[0]
    van_candidate = state.copy()
    operators._apply_move(van_candidate, customer, operators._copy_move(van_move))

    drone_moves = operators._enumerate_feasible_drone_moves(customer, state, data, config)
    same_move = next(
        move
        for move in drone_moves
        if move.sortie["launch_van_id"] == move.sortie["recovery_van_id"]
    )
    same_drone_candidate = state.copy()
    operators._apply_move(
        same_drone_candidate, customer, operators._copy_move(same_move)
    )

    cross_config, cross_data, cross_state, cross_customer, launch_van, recovery_van = (
        _cross_van_fixture()
    )
    cross_moves = operators._enumerate_feasible_drone_moves(
        cross_customer, cross_state, cross_data, cross_config
    )
    cross_move = next(
        move
        for move in cross_moves
        if move.sortie["launch_van_id"] == launch_van
        and move.sortie["recovery_van_id"] == recovery_van
    )
    cross_candidate = cross_state.copy()
    operators._apply_move(
        cross_candidate, cross_customer, operators._copy_move(cross_move)
    )

    infeasible = van_candidate.copy()
    infeasible.unassigned = [data.customers[0]]

    return [
        ("van", config, data, van_candidate),
        ("same_van_drone", config, data, same_drone_candidate),
        ("cross_van_flexible_docking", cross_config, cross_data, cross_candidate),
        ("infeasible", config, data, infeasible),
    ]


@pytest.mark.parametrize(
    "name,config,data,state",
    _materialized_candidates(),
    ids=lambda value: value if isinstance(value, str) else None,
)
def test_context_and_no_context_are_exactly_equivalent(name, config, data, state) -> None:
    baseline_state = state.copy()
    context_state = state.copy()

    baseline_total, baseline_breakdown = objective(baseline_state, data, config)
    baseline_feasible, baseline_violations = check_solution_feasible(
        baseline_state, data, config
    )

    context = build_evaluation_context(context_state, data, config)
    context_total, context_breakdown = objective(
        context_state,
        data,
        config,
        evaluation_context=context,
    )
    context_feasible, context_violations = check_solution_feasible(
        context_state,
        data,
        config,
        evaluation_context=context,
    )

    assert context_total == baseline_total, name
    assert context_breakdown == baseline_breakdown, name
    assert context_feasible is baseline_feasible, name
    assert context_violations == baseline_violations, name
    assert context_state.timing == baseline_state.timing, name


def test_context_is_deeply_immutable() -> None:
    config, data, state = _fixture()
    context = build_evaluation_context(state, data, config)

    with pytest.raises(FrozenInstanceError):
        context.owner_state_id = -1
    with pytest.raises(TypeError):
        context.timing["van_waiting_time"] = -1.0
    sequence = next(iter(context.timing["van_arrival_sequence_by_van"].values()))
    assert isinstance(sequence, tuple)
    with pytest.raises(TypeError):
        sequence[0]["arrival_time"] = -1.0


def test_wrong_candidate_context_fails_fast() -> None:
    config, data, state = _fixture()
    other = state.copy()
    context = build_evaluation_context(state, data, config)

    with pytest.raises(EvaluationContextError, match="different candidate"):
        objective(other, data, config, evaluation_context=context)


def test_mutated_candidate_context_fails_fast() -> None:
    config, data, state = _fixture()
    context = build_evaluation_context(state, data, config)
    state.unassigned.append(data.customers[0])

    with pytest.raises(EvaluationContextError, match="changed after"):
        objective(state, data, config, evaluation_context=context)


def test_completed_candidate_session_cannot_be_reused() -> None:
    config, data, state = _fixture()
    session = CandidateEvaluationSession(state, data, config)
    session.evaluate()

    with pytest.raises(EvaluationContextError, match="already closed"):
        session.evaluate()


def test_context_is_not_persisted_and_does_not_keep_candidate_alive() -> None:
    config, data, state = _fixture()
    session = CandidateEvaluationSession(state, data, config)
    context_ref = weakref.ref(session.context)
    state_ref = weakref.ref(state)
    session.evaluate()

    assert "evaluation_context" not in state.__dict__
    assert "evaluation_context" not in state.metadata
    del state
    del session
    gc.collect()
    assert state_ref() is None
    assert context_ref() is None


def test_completed_candidate_session_releases_process_cache_entries() -> None:
    config, data, state = _fixture()
    session = CandidateEvaluationSession(state, data, config)
    cache_key = (id(state), session.context.business_signature)

    assert cache_key in alns_profile._CACHE.get("timing", {})
    session.evaluate()

    assert all(cache_key not in cache for cache in alns_profile._CACHE.values())


def test_unique_candidate_keys_are_not_retained_after_scope() -> None:
    alns_profile.reset_profile()
    alns_profile.begin_local_feasibility_scope()
    try:
        assert alns_profile.record_local_drone_candidate(("unique", 1)) is True
    finally:
        alns_profile.end_local_feasibility_scope()

    assert alns_profile._LOCAL_FEASIBILITY_KEY_COUNTS == {}
