"""One search loop for reproducible LNS, ALNS and RL-ALNS comparisons."""

import math
import random
import time
from dataclasses import dataclass, field

from .operators import ACTION_NAMES, DESTROY_NAMES, REPAIR_NAMES, build_initial_solution, destroy, repair
from .rl import QLearningAgent, encode_state


@dataclass(frozen=True)
class SearchConfig:
    max_iter: int = 500
    remove_ratio: float = 0.2
    init_temp: float = 1000.0
    cooling: float = 0.995
    seed: int = 0
    reaction_factor: float = 0.2
    segment_length: int = 50
    max_no_improve: int = 100  # 0 disables early stopping
    time_limit: float = 0.0  # 0 disables wall time limit

    def __post_init__(self):
        if self.max_iter < 0 or not 0 < self.remove_ratio <= 1 or self.init_temp < 0 or not 0 < self.cooling <= 1 or not 0 < self.reaction_factor <= 1 or self.segment_length < 1 or self.max_no_improve < 0 or self.time_limit < 0:
            raise ValueError("Invalid search configuration")
        if any(not math.isfinite(v) for v in (self.remove_ratio, self.init_temp, self.cooling, self.reaction_factor, self.time_limit)):
            raise ValueError("Search parameters must be finite")


@dataclass
class SearchResult:
    best: object
    algorithm: str
    initial_objective: float
    elapsed: float
    iterations: int
    stop_reason: str
    history: list = field(default_factory=list)
    operator_counts: dict = field(default_factory=dict)
    weights: dict = field(default_factory=dict)

    @property
    def best_cost(self):
        return self.best.objective()

    def summary(self):
        evaluation = self.best.evaluate()
        return {"algorithm": self.algorithm, "initial_objective": self.initial_objective,
                "iterations": self.iterations, "elapsed_seconds": self.elapsed,
                "stop_reason": self.stop_reason, **evaluation.to_dict(),
                "operator_counts": self.operator_counts, "alns_weights": self.weights}


def roulette(weights, rng):
    x = rng.random()*sum(weights)
    for i, weight in enumerate(weights):
        x -= weight
        if x <= 0:
            return i
    return len(weights)-1


def solve(data, algorithm="rl-alns", config=None, agent=None, training=True):
    """Return the lowest-cost feasible solution if one was visited, else penalized best.

    Learning updates use the accepted next state, including rejected actions.
    Terminal transitions never bootstrap. Frozen inference never changes a policy.
    """
    if algorithm not in {"lns", "alns", "rl-alns"}:
        raise ValueError(f"Unknown algorithm {algorithm}")
    config = config or SearchConfig()
    agent = agent or QLearningAgent()
    rng, start = random.Random(config.seed), time.perf_counter()
    cur = build_initial_solution(data)
    current = cur.evaluate()
    initial = current.objective
    best, best_cost = cur.clone(), initial
    feasible_best, feasible_cost = (cur.clone(), initial) if current.feasible else (None, math.inf)
    weights = [[1.0]*len(DESTROY_NAMES), [1.0]*len(REPAIR_NAMES)]
    scores, counts = [[0.0]*4, [0.0]*4], [[0]*4, [0]*4]
    history, action_counts = [], {name: 0 for name in ACTION_NAMES}
    no_improve, temp, stop = 0, config.init_temp, "max_iter"
    for it in range(config.max_iter):
        if config.time_limit and time.perf_counter()-start >= config.time_limit:
            stop = "time_limit"
            break
        old_cost, old_best = current.objective, best_cost
        state_key = encode_state(it, config.max_iter, no_improve, config.max_no_improve, old_cost, best_cost, current.feasible)
        if algorithm == "lns":
            action = 2*4  # worst destroy + greedy repair
        elif algorithm == "alns":
            action = roulette(weights[0], rng)*4 + roulette(weights[1], rng)
        else:
            action = agent.choose(state_key, rng, training=training)
        didx, ridx = divmod(action, 4)
        candidate = cur.clone()
        removed = destroy(candidate, didx, rng, config.remove_ratio)
        repair(candidate, removed, ridx, rng)
        evaluated = candidate.evaluate()
        if not math.isfinite(evaluated.objective):
            raise ValueError("Nonfinite objective; check input and vehicle parameters")
        delta = evaluated.objective-old_cost
        accepted = delta < -1e-9 if algorithm == "lns" else (delta <= 0 or (temp > 1e-12 and rng.random() < math.exp(-delta/temp)))
        if accepted:
            cur, current = candidate, evaluated
        improved = evaluated.objective < best_cost-1e-9
        if improved:
            best, best_cost, no_improve = candidate.clone(), evaluated.objective, 0
        else:
            no_improve += 1
        if evaluated.feasible and evaluated.objective < feasible_cost:
            feasible_best, feasible_cost = candidate.clone(), evaluated.objective
        stop_patience = bool(config.max_no_improve and no_improve >= config.max_no_improve)
        stop_time = bool(config.time_limit and time.perf_counter()-start >= config.time_limit)
        terminal = it+1 >= config.max_iter or stop_patience or stop_time
        next_key = encode_state(it+1, config.max_iter, no_improve, config.max_no_improve, current.objective, best_cost, current.feasible)
        scale = max(abs(initial), 1.0)
        reward = max(-1.0, min(1.0, (old_cost-current.objective)/scale))
        reward += max(0.0, min(1.0, (old_best-best_cost)/scale))
        reward += 0.05 if accepted else -0.05
        if algorithm == "rl-alns" and training:
            agent.update(state_key, action, reward, next_key, terminal)
        if algorithm == "alns":
            score = 6.0 if improved else 3.0 if accepted and delta < -1e-9 else 1.0 if accepted else 0.0
            for k, idx in enumerate((didx, ridx)):
                scores[k][idx] += score
                counts[k][idx] += 1
            if (it+1) % config.segment_length == 0:
                for k in range(2):
                    for idx in range(4):
                        if counts[k][idx]:
                            weights[k][idx] = max(1e-6, (1-config.reaction_factor)*weights[k][idx]
                                                 + config.reaction_factor*scores[k][idx]/counts[k][idx])
                        scores[k][idx], counts[k][idx] = 0.0, 0
        temp *= config.cooling
        action_counts[ACTION_NAMES[action]] += 1
        history.append({"iteration": it+1, "action": ACTION_NAMES[action], "state": ",".join(map(str, state_key)),
                        "removed": len(removed), "candidate_objective": evaluated.objective,
                        "current_objective": current.objective, "best_objective": best_cost,
                        "best_feasible_objective": feasible_cost if feasible_best is not None else None,
                        "candidate_feasible": evaluated.feasible, "accepted": accepted,
                        "reward": reward if algorithm == "rl-alns" else None,
                        "epsilon": agent.epsilon if algorithm == "rl-alns" and training else None,
                        "temperature": temp, "no_improve": no_improve})
        if stop_patience or stop_time:
            stop = "max_no_improve" if stop_patience else "time_limit"
            break
    if algorithm == "rl-alns" and training:
        agent.episodes += 1
    chosen = feasible_best if feasible_best is not None else best
    chosen.evaluate()
    return SearchResult(chosen, algorithm, initial, time.perf_counter()-start, len(history), stop,
                        history, action_counts,
                        {"destroy": weights[0], "repair": weights[1]} if algorithm == "alns" else {})


def run_alns(data, **kwargs):
    result = solve(data, "alns", SearchConfig(**kwargs))
    return result.best, result.best_cost


def run_lns(data, **kwargs):
    result = solve(data, "lns", SearchConfig(**kwargs))
    return result.best, result.best_cost


def run_rl_alns(data, *, agent=None, training=True, **kwargs):
    result = solve(data, "rl-alns", SearchConfig(**kwargs), agent, training)
    return result.best, result.best_cost
