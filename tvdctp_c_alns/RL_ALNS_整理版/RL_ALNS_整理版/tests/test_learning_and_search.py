import json
import random
from copy import deepcopy
import pytest
from rl_alns.operators import build_initial_solution, destroy, repair, insertion_options
from rl_alns.rl import QLearningAgent, RLConfig, encode_state
from rl_alns.search import solve, SearchConfig


def test_q_update_bootstraps_and_terminal_does_not():
    agent = QLearningAgent(RLConfig(alpha=0.5, gamma=0.9))
    s, ns = (0, 0, 0, 1), (1, 0, 0, 1)
    agent.q[ns] = [2.0]*16
    agent.update(s, 3, 1, ns)
    assert agent.values(s)[3] == pytest.approx(1.4)
    agent.update(s, 3, 1, ns, terminal=True)
    assert agent.values(s)[3] == pytest.approx(1.2)
    assert agent.updates == 2 and agent.visits[s][3] == 2


def test_state_bins_and_epsilon_floor():
    assert encode_state(99, 100, 100, 100, 150, 100, False) == (4, 2, 2, 0)
    agent = QLearningAgent(RLConfig(epsilon=0.1, epsilon_min=0.05, epsilon_decay=0.1))
    agent.update((0, 0, 0, 0), 0, 0, (0, 0, 0, 0), True)
    assert agent.epsilon == 0.05


def test_checkpoint_roundtrip_and_old_weights_rejected(tmp_path):
    agent = QLearningAgent()
    agent.update((0, 0, 0, 1), 2, 0.5, (1, 0, 0, 1), True)
    path = tmp_path / "model.json"
    agent.save(path)
    loaded = QLearningAgent.load(path)
    assert loaded.q == agent.q and loaded.visits == agent.visits
    assert loaded.epsilon == agent.epsilon
    path.write_text(json.dumps({"destroy_weights": [1]*4, "repair_weights": [1]*4}), encoding="utf-8")
    with pytest.raises(ValueError, match="Not an RL policy"):
        QLearningAgent.load(path)


@pytest.mark.parametrize("didx", range(4))
@pytest.mark.parametrize("ridx", range(4))
def test_all_operator_pairs_preserve_service_pool(demo, didx, ridx):
    state = build_initial_solution(demo)
    rng = random.Random(42)
    removed = destroy(state, didx, rng, 0.5)
    assert set(demo.customers)-state.served_nodes() == set(removed)
    repair(state, removed, ridx, rng)
    e = state.evaluate()
    assert state.served_nodes() == set(demo.customers)
    assert "duplicate_orders" not in e.violations
    assert "missing_orders" not in e.violations
    assert "structure" not in e.violations


def test_trial_insertion_restores_paths_and_ids(demo):
    state = build_initial_solution(demo)
    state.remove_customers([4])
    state.evaluate()
    paths = [(r["type"], r["id"], r["path"][:], r.get("carried_drones", [])[:]) for r in state.routes]
    counts = state._next_id.copy()
    options = insertion_options(state, 4)
    assert options
    assert counts == state._next_id
    assert paths == [(r["type"], r["id"], r["path"][:], r.get("carried_drones", [])[:]) for r in state.routes]


@pytest.mark.parametrize("algorithm", ["lns", "alns", "rl-alns"])
def test_reproducible_search_and_feasible_output(demo, algorithm):
    cfg = SearchConfig(max_iter=15, max_no_improve=0, seed=7, segment_length=3)
    a, b = solve(demo, algorithm, cfg), solve(demo, algorithm, cfg)
    assert a.history == b.history
    assert a.best_cost == b.best_cost
    assert a.best.evaluate().feasible
    assert a.iterations == 15
    costs = [h["best_objective"] for h in a.history]
    assert costs == sorted(costs, reverse=True)


def test_frozen_inference_does_not_modify_agent(demo):
    agent = QLearningAgent()
    solve(demo, config=SearchConfig(max_iter=10, max_no_improve=0), agent=agent)
    before = deepcopy(vars(agent))
    result = solve(demo, config=SearchConfig(max_iter=10, max_no_improve=0), agent=agent, training=False)
    assert vars(agent) == before
    assert all(h["epsilon"] is None for h in result.history)


def test_early_stopping_and_zero_iterations(demo):
    result = solve(demo, "lns", SearchConfig(max_iter=100, max_no_improve=1))
    assert result.stop_reason == "max_no_improve" and result.iterations < 100
    empty = solve(demo, config=SearchConfig(max_iter=0))
    assert empty.iterations == 0 and empty.best.evaluate().feasible


def test_bad_configuration():
    with pytest.raises(ValueError):
        SearchConfig(remove_ratio=0)
    with pytest.raises(ValueError):
        RLConfig(epsilon_min=0.8)
