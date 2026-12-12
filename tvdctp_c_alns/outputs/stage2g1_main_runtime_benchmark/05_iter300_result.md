# 300-Iteration Request Result

- Exit code: 0
- Requested iterations: 300
- Actual iterations: 161
- Early stop: YES
- No-improve counter at return: 100
- Wall-clock: 5519.072156 s (91.984536 min); scope: PowerShell process wall
- Observer main wall: 4885.777456 s
- Solver runtime: 4883.579995 s (81.393000 min)
- Initial solution phase: 18.679460 s
- Wall / actual iteration: 34.279951 s
- Solver / actual iteration: 30.332795 s
- Regret calls: 52
- Regret total: 4667.985527 s (77.799759 min)
- Regret share of solver: 95.5853%
- Regret mean / P50 / P90 / P95: 89.768952 / 45.255312 / 186.375906 / 271.757795 s
- Longest Regret: 717.465855 s at iteration 120, action 14, unassigned_before=13, candidates=28095
- Best objective: 1070.937442697953
- Final feasible: True
- Violations: 0
- Final unassigned: []
- Final State fingerprint: `52ccf994b49f229f6f2f90330a894378ba7a518d31b2b118500e15914a538731`
- Operator mode values in history: `paper_mode` only
- Action ID range: 0 through 15; all are within 0–15
- Action counts: 0:11, 1:11, 2:16, 3:7, 4:7, 5:10, 6:13, 7:9, 8:12, 9:8, 10:10, 11:10, 12:9, 13:10, 14:13, 15:5
- Evaluation Context: active_end=0, built=414105, closed=414105

REQUESTED ITERATIONS = 300

ACTUAL ITERATIONS = 161

EARLY STOP = YES (`max_no_improve=100`)

FULL 300-ITERATION WALL TIME NOT CLAIMED.

Timing note: the 20-run PowerShell session result was not retained by the first session handoff, so its wall is the observer's `perf_counter` span around real `main.py`. The 100 and 300-request walls are the retained PowerShell process-wall Stopwatches and include interpreter teardown.
