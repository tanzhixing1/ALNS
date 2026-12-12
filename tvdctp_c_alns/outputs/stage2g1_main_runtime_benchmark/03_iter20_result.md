# 20-Iteration Request Result

- Exit code: 0
- Requested iterations: 20
- Actual iterations: 20
- Early stop: NO
- No-improve counter at return: 9
- Wall-clock: 326.223993 s (5.437067 min); scope: observer main wall
- Observer main wall: 326.223993 s
- Solver runtime: 325.860064 s (5.431001 min)
- Initial solution phase: 26.863739 s
- Wall / actual iteration: 16.311200 s
- Solver / actual iteration: 16.293003 s
- Regret calls: 5
- Regret total: 272.698668 s (4.544978 min)
- Regret share of solver: 83.6858%
- Regret mean / P50 / P90 / P95: 54.539734 / 49.911473 / 96.025161 / 107.754524 s
- Longest Regret: 119.483888 s at iteration 10, action 2, unassigned_before=7, candidates=32718
- Best objective: 1123.110178584750
- Final feasible: True
- Violations: 0
- Final unassigned: []
- Final State fingerprint: `96b315b080cc225bb37a3f25e5861f7a291a41ea8cb45be09a9ba6777efa26c8`
- Operator mode values in history: `paper_mode` only
- Action ID range: 0 through 15; all are within 0–15
- Action counts: 0:2, 1:3, 2:3, 3:0, 4:3, 5:0, 6:1, 7:1, 8:1, 9:0, 10:1, 11:1, 12:0, 13:3, 14:0, 15:1
- Evaluation Context: active_end=0, built=37941, closed=37941

Timing note: the 20-run PowerShell session result was not retained by the first session handoff, so its wall is the observer's `perf_counter` span around real `main.py`. The 100 and 300-request walls are the retained PowerShell process-wall Stopwatches and include interpreter teardown.
