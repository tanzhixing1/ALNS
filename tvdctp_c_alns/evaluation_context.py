from __future__ import annotations

import weakref
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Mapping, Tuple

from alns_profile import (
    discard_state_cache,
    enter_evaluation_context,
    exit_evaluation_context,
    increment,
)
from state import TVDState


class EvaluationContextError(RuntimeError):
    """Raised when candidate-scoped derived facts are used outside their owner."""


def _freeze(value: Any) -> Any:
    """Return a recursively immutable view with no caller-owned mutable leaves."""

    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    if isinstance(value, tuple):
        return tuple(_freeze(item) for item in value)
    if isinstance(value, set):
        return frozenset(_freeze(item) for item in value)
    return value


@dataclass(frozen=True, slots=True, weakref_slot=True)
class EvaluationContext:
    """Immutable, one-candidate snapshot of exact shared derived evaluation facts."""

    _owner_ref: weakref.ReferenceType[TVDState]
    owner_state_id: int
    data_id: int
    config_id: int
    business_signature: Tuple[object, ...]
    timing: Mapping[str, object]

    def validate(self, state: TVDState, data: Any, config: Any) -> Tuple[object, ...]:
        """Fail fast on wrong-owner, wrong-input, or stale business State use."""

        increment("evaluation_context_validations")
        owner = self._owner_ref()
        if owner is not state or id(state) != self.owner_state_id:
            raise EvaluationContextError(
                "evaluation context belongs to a different candidate State"
            )
        if id(data) != self.data_id or id(config) != self.config_id:
            raise EvaluationContextError(
                "evaluation context data/config inputs do not match its build inputs"
            )
        current_signature = state.cache_signature()
        if current_signature != self.business_signature:
            raise EvaluationContextError(
                "candidate State changed after its evaluation context was built"
            )
        return current_signature


def build_evaluation_context(
    state: TVDState,
    data: Any,
    config: Any,
) -> EvaluationContext:
    """Compute authoritative timing once and freeze the normalized derived facts."""

    from feasibility import compute_timing

    timing = compute_timing(state, data, config)
    normalized_signature = state.cache_signature()
    increment("evaluation_contexts_built")
    return EvaluationContext(
        _owner_ref=weakref.ref(state),
        owner_state_id=id(state),
        data_id=id(data),
        config_id=id(config),
        business_signature=normalized_signature,
        timing=_freeze(timing),
    )


class CandidateEvaluationSession:
    """One-shot owner for a candidate Context and its objective/checker lifecycle."""

    __slots__ = ("_state", "_data", "_config", "context", "_closed")

    def __init__(self, state: TVDState, data: Any, config: Any) -> None:
        self._state = state
        self._data = data
        self._config = config
        self.context = build_evaluation_context(state, data, config)
        self._closed = False
        enter_evaluation_context()

    def evaluate(self):
        if self._closed:
            raise EvaluationContextError("candidate evaluation session is already closed")
        from objective import objective

        try:
            return objective(
                self._state,
                self._data,
                self._config,
                evaluation_context=self.context,
            )
        finally:
            discard_state_cache(self._state, self.context.business_signature)
            self._closed = True
            exit_evaluation_context()
            self._state = None
            self._data = None
            self._config = None


def evaluate_candidate_objective(state: TVDState, data: Any, config: Any):
    """Evaluate one materialized candidate with one non-persistent Context."""

    return CandidateEvaluationSession(state, data, config).evaluate()
