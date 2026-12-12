# Stage 2G.1 Gate Decision

| Gate | Result |
|---|---|
| Frozen baseline worktree | PASS |
| Context immutable/candidate-scoped | PASS |
| Ownership/stale misuse | PASS |
| Objective/checker/violations | PASS |
| Formal timing facts | PASS |
| Regret and solver trajectory | PASS |
| Heavy median improvement >=15% | PASS |
| Derived execution reduction >=20% | PASS |
| Solver median improvement >=10% | PASS |
| P95 regression <=10% | PASS |
| Peak private increase <=10% | PASS |
| Full regression 303/303 | PASS |
| No 2G.2/2G.3/approximation/Stage3 | PASS |

```text
CANDIDATE-SCOPED IMMUTABLE EVALUATION CONTEXT PASS
OBJECTIVE/CHECKER SHARED DERIVATION PASS
TIMING FORMAL-FACT EQUIVALENCE PASS
TRUE REGRET-2 SEMANTIC EQUIVALENCE PASS
SOLVER TRAJECTORY EQUIVALENCE PASS
PERFORMANCE ACCEPTANCE PASS
FULL REGRESSION PASS
STAGE 2G.1 COMPLETE
STAGE 2G.2 READY
STAGE 2G.3 HELD
STAGE 3 HELD
```

Current report HEAD: `0a92facae24bf8e1a06d57c3585e122b5d58c21c`. Stage 2G.1 commit: `0a92facae24bf8e1a06d57c3585e122b5d58c21c`.
