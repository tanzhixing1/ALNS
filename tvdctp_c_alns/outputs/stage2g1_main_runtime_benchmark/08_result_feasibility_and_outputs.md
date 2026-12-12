# Result Feasibility and Output Audit

| Request | Actual | Summary | History rows | Final feasible | Violations | Final State fingerprint |
|---:|---:|---|---:|---|---:|---|
| 20 | 20 | readable | 20 | True | 0 | `96b315b080cc225bb37a3f25e5861f7a291a41ea8cb45be09a9ba6777efa26c8` |
| 100 | 100 | readable | 100 | True | 0 | `52ccf994b49f229f6f2f90330a894378ba7a518d31b2b118500e15914a538731` |
| 300 | 161 | readable | 161 | True | 0 | `52ccf994b49f229f6f2f90330a894378ba7a518d31b2b118500e15914a538731` |

Every run directory contains readable `summary.txt`, `history.csv`, `route_plan_detail.txt`, `route_plan_detail.csv`, `load_timeline.md`, `convergence.png`, `routes.png`, and `route_load_timeline.png`. Final feasibility came from the canonical checker executed by the production solver/evaluation path; the observer added no objective or checker calls.

Context and control-flow audit:

- evaluation Context active at return: 0 for all formal runs
- Context build/close counts: equal for all formal runs
- RemovalStructuralContext: no assertion/contract exception from the solver's per-iteration boundary checks
- history operator mode: only `paper_mode`
- history action IDs: only 0–15
- operator reroll: no runtime evidence
- action masking: no runtime evidence
- silent `extended_mode` switch: no runtime evidence
- cross-operator fallback: no runtime evidence; source contains generic stable-value/local-candidate helpers named “fallback”, but they are not an operator-mode fallback, reroll, or replacement of the selected paper action
- global optimum claim: none
