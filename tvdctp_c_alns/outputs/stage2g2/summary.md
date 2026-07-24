# Stage 2G.1R.1 / Stage 2G.2 Result

## A. Exit lag

- Classification: D — interpreter shutdown retained a large candidate object graph.
- Existing 300-request evidence: 420,624 timing executions and 997,027 unique
  candidate keys; module-level timing caches and the diagnostic key Counter
  retained short-lived candidate data after output had completed.
- Fix: candidate evaluation sessions now discard their process-cache entry, and
  diagnostics retain only keys that are actually duplicated.
- Real 100-request boundaries (seconds from observer start):
  solver returned 739.777391; output finished 739.921775; main returned
  739.923391; interpreter shutdown started 739.923605.
- Main-return to shutdown-start delay: 0.000214 s. The process exited normally
  in the same observer poll, with no minute-scale lag.

## B. State.copy reduction

- Heavy baseline full `State.copy`: 17,786 calls.
- Heavy current full `State.copy`: 16 calls; 17,770 short-lived candidates use
  the dedicated selective materialization path.
- Baseline full-deepcopy operations: 124,502; current full-deepcopy operations:
  112, plus 17,770 selective sortie deepcopies.
- Scheme: selective copy. Candidate-written structures are isolated; Stage-1
  routes, assignments and resource maps that canonical timing/objective/checker
  only read are shared.

## C. Semantic equivalence

- Exact candidates compared: 17,743.
- Candidate/objective/checker/timing mismatches: 0/0/0/0.
- Baseline digest:
  `a466aefd40f5ae1871f995cd7927e4d88d26409f0a05a7cafd1026784b1a2d65`.
- Optimized digest:
  `a466aefd40f5ae1871f995cd7927e4d88d26409f0a05a7cafd1026784b1a2d65`.
- First/second/regret and selected customer/move mismatches: 0.
- Small solver action, accept/reject, current/best, objective and final State
  mismatches: 0.

## D. Performance

- Heavy baseline median: 92.550483 s.
- Heavy optimized runs: 63.418029 / 52.814666 / 48.051367 s.
- Heavy optimized median: 52.814666 s (42.93% faster; 1.75x).
- Solver baseline median: 2.530706 s.
- Solver optimized runs: 2.130644 / 1.991940 / 2.064981 s.
- Solver optimized median: 2.064981 s (18.40% faster; 1.23x).
- Peak private bytes: baseline 1,190,133,760; current conservative maximum
  1,185,775,616 (no regression).

## E. Real main

- Fixture: 20 customers / 2 containers / 100 requested / seed 42 / paper mode.
- Actual iterations: 100; early stop: no.
- Best objective: 1070.9374426979527; feasible: true; violations: none.
- Solver: 1532.754 s baseline -> 739.768427 s current (51.74% faster; 2.07x).
- Wall: 1609.629 s baseline -> approximately 739.924 s current
  (54.03% faster; 2.18x).

## F. Tests and scope

- Focused: 80 passed.
- Full pytest: 309 passed, 0 failed, 5 expected warning cases.
- Candidate generation, objective formula, checker rules, incremental timing,
  selective Regret, approximation, Stage 2G.3 and PPO/RL: unchanged.

## Decision

- EXIT-LAG ROOT CAUSE FOUND.
- STAGE 2G.2 COMPLETE.
- STAGE 2G.3 READY, but HELD.
