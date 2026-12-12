# 100-Iteration Request Result

- Exit code: 0
- Requested iterations: 100
- Actual iterations: 100
- Early stop: NO
- No-improve counter at return: 39
- Wall-clock: 2742.002453 s (45.700041 min); scope: PowerShell process wall
- Observer main wall: 2640.786018 s
- Solver runtime: 2640.150561 s (44.002509 min)
- Initial solution phase: 27.504617 s
- Wall / actual iteration: 27.420025 s
- Solver / actual iteration: 26.401506 s
- Regret calls: 28
- Regret total: 2445.629074 s (40.760485 min)
- Regret share of solver: 92.6322%
- Regret mean / P50 / P90 / P95: 87.343895 / 45.071710 / 181.069207 / 220.801391 s
- Longest Regret: 572.660522 s at iteration 10, action 2, unassigned_before=7, candidates=32718
- Best objective: 1070.937442697953
- Final feasible: True
- Violations: 0
- Final unassigned: []
- Final State fingerprint: `52ccf994b49f229f6f2f90330a894378ba7a518d31b2b118500e15914a538731`
- Operator mode values in history: `paper_mode` only
- Action ID range: 0 through 15; all are within 0–15
- Action counts: 0:6, 1:8, 2:12, 3:5, 4:4, 5:8, 6:6, 7:4, 8:8, 9:5, 10:4, 11:9, 12:5, 13:7, 14:6, 15:3
- Evaluation Context: active_end=0, built=243668, closed=243668

Timing note: the 20-run PowerShell session result was not retained by the first session handoff, so its wall is the observer's `perf_counter` span around real `main.py`. The 100 and 300-request walls are the retained PowerShell process-wall Stopwatches and include interpreter teardown.
