"""Tabular Q-learning with a versioned, validated policy checkpoint."""

import json
import math
from dataclasses import dataclass
from pathlib import Path

from .operators import ACTION_NAMES

STATE_SCHEMA = "v1:progress5,stagnation3,gap3,feasible2"


@dataclass(frozen=True)
class RLConfig:
    alpha: float = 0.2
    gamma: float = 0.9
    epsilon: float = 0.3
    epsilon_min: float = 0.05
    epsilon_decay: float = 0.995

    def __post_init__(self):
        if not (0 < self.alpha <= 1 and 0 <= self.gamma <= 1
                and 0 <= self.epsilon_min <= self.epsilon <= 1 and 0 < self.epsilon_decay <= 1):
            raise ValueError("Invalid learning rate, discount or exploration settings")


def encode_state(iteration, max_iter, no_improve, patience, cost, best_cost, feasible):
    progress = min(4, int(5*iteration/max(1, max_iter)))
    stagnation = min(2, int(3*no_improve/max(1, patience or max_iter)))
    gap = max(0.0, (cost-best_cost)/max(abs(best_cost), 1.0))
    return (progress, stagnation, 0 if gap < 0.01 else 1 if gap < 0.1 else 2, int(feasible))


class QLearningAgent:
    def __init__(self, config=None):
        self.config = config or RLConfig()
        self.epsilon = self.config.epsilon
        self.q, self.visits = {}, {}
        self.updates, self.episodes = 0, 0

    def values(self, state):
        return self.q.get(tuple(state), [0.0]*len(ACTION_NAMES))

    def choose(self, state, rng, training=True):
        if training and rng.random() < self.epsilon:
            return rng.randrange(len(ACTION_NAMES))
        values = self.values(state)
        best = max(values)
        # Random tie break avoids always choosing action zero in unseen states.
        return rng.choice([i for i, v in enumerate(values) if abs(v-best) < 1e-12])

    def update(self, state, action, reward, next_state, terminal=False):
        if action not in range(len(ACTION_NAMES)) or not math.isfinite(reward):
            raise ValueError("Invalid action or nonfinite reward")
        state = tuple(state)
        values = self.q.setdefault(state, [0.0]*len(ACTION_NAMES))
        target = reward + (0.0 if terminal else self.config.gamma*max(self.values(next_state)))
        values[action] += self.config.alpha*(target-values[action])
        counts = self.visits.setdefault(state, [0]*len(ACTION_NAMES))
        counts[action] += 1
        self.updates += 1
        self.epsilon = max(self.config.epsilon_min, self.epsilon*self.config.epsilon_decay)

    def save(self, path):
        payload = {"format": "rl_alns_qlearning", "version": 1, "state_schema": STATE_SCHEMA,
                   "actions": list(ACTION_NAMES), "config": vars(self.config), "epsilon": self.epsilon,
                   "updates": self.updates, "episodes": self.episodes,
                   "q": {",".join(map(str, s)): v for s, v in self.q.items()},
                   "visits": {",".join(map(str, s)): v for s, v in self.visits.items()}}
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix+".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
        tmp.replace(path)

    @classmethod
    def load(cls, path):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("format") != "rl_alns_qlearning" or data.get("version") != 1:
            raise ValueError("Not an RL policy checkpoint. Old ALNS weights cannot be loaded as Q-values.")
        if data.get("actions") != list(ACTION_NAMES) or data.get("state_schema") != STATE_SCHEMA:
            raise ValueError("Policy action order or state schema mismatch")
        agent = cls(RLConfig(**data["config"]))
        for key, values in data["q"].items():
            state = tuple(map(int, key.split(",")))
            if len(state) != 4 or any(not 0 <= s < bound for s, bound in zip(state, (5, 3, 3, 2))) or len(values) != len(ACTION_NAMES) or any(not math.isfinite(float(v)) for v in values):
                raise ValueError("Malformed Q-table")
            agent.q[state] = list(map(float, values))
        for key, values in data.get("visits", {}).items():
            state = tuple(map(int, key.split(",")))
            if state not in agent.q or len(values) != len(ACTION_NAMES) or any(not isinstance(v, int) or v < 0 for v in values):
                raise ValueError("Malformed visit counts")
            agent.visits[state] = values
        agent.epsilon = float(data["epsilon"])
        agent.updates, agent.episodes = int(data["updates"]), int(data.get("episodes", 0))
        if not math.isfinite(agent.epsilon) or not 0 <= agent.epsilon <= 1 or min(agent.updates, agent.episodes) < 0:
            raise ValueError("Malformed policy metadata")
        return agent
