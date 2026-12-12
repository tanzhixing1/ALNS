# Stage 2G.1 Candidate-scoped Immutable Shared Evaluation Context

Status: **STAGE 2G.1 COMPLETE — STAGE 2G.2 READY — STAGE 2G.3/STAGE 3 HELD**.

One frozen, candidate-scoped Context now shares exact timing, physical-route,
physical-sortie and carrier facts between objective and the canonical checker.
All 17,743 heavy candidates, 55 small candidates, Regret choices,
solver trajectory and final States match the frozen Oracle. Four linked/relaunch
candidates only reduce the non-business `timing_iterations` diagnostic from 6
to 5; every final timing fact is exact.

Heavy median improves `109.692015s` → `92.550483s`
(15.63%); timing executions fall 49.74%; solver median
improves 33.03%; private peak does not regress. Final regression:
303/303 passed. No State.copy reduction, incremental evaluation, selective
Regret, approximation or PPO/RL was introduced.

Commit: `0a92facae24bf8e1a06d57c3585e122b5d58c21c`.
