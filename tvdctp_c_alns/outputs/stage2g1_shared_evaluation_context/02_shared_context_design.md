# Shared Evaluation Context Design (pre-implementation)

## Current duplicated work

`objective()` requests complete timing through `compute_waiting_minutes()`, then
calls the canonical `check_solution_feasible()`. The checker requests complete
timing again. Timing normalizes sortie positions, carrier identity and
synchronization fields in-place, so the second request often sees a different
business signature and performs the fixed-point schedule a second time.

Objective consumes waiting totals and physical-drone usage from timing. Checker
consumes complete route/sortie timing, fixed-point recovery events, physical
sortie/carrier continuity, warehouse launch/return counts and dynamic carried
drone capacity. These facts have exactly the same State/data/config inputs and
are safe to share within one already materialized candidate.

## Context

The minimal Context is a frozen dataclass containing:

- a weak owner reference and owner object identity;
- data and config object identities;
- the post-normalization immutable business signature;
- a recursively frozen timing tree containing the authoritative timing,
  physical-route, physical-sortie and carrier-derived facts.

It deliberately excludes objective totals/breakdowns, feasibility, violations,
first/second moves, regret, rank, RNG and any mutable State reference/result.
Objective and checker continue executing their complete formal rules.

## Ownership and lifecycle

`State.copy -> apply move -> build Context once -> objective -> canonical
checker -> close session -> discard candidate/Context`. Every consumer validates
owner/data/config identity and the unchanged business signature. A wrong State
or a business mutation fails fast. A one-shot candidate evaluation session
prevents reuse after completion. No Context is written to State metadata or
timing, copied into current/best, persisted between candidates/rounds, or used
as a cache key.

The no-Context API remains the frozen path. Signature behavior and semantics are
not optimized in Stage 2G.1: **SIGNATURE OPTIMIZATION DEFERRED**.

