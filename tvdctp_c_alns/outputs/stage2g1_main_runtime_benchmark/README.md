# Stage 2G.1R Main Runtime Benchmark

Status: **COMPLETE**.

This directory contains the real-main runtime evidence for the current-code **20-customer / 2-container generated-instance benchmark**. It is not a reproduction of the paper's original 20-customer data set.

Key result: 20/20 and 100/100 completed; the 300 request legally early-stopped at 161 iterations with `max_no_improve=100`. All final states were canonically feasible with zero violations, all history remained paper mode with action IDs 0–15, and no Context leak was observed.

Required artifacts `00_environment.md` through `12_gate_decision.md`, plus the three `*a.csv` machine-readable summaries, are present. Raw observer JSON and normal main outputs are retained locally in this directory.

No production/test/config change and no commit were created. Stage 2G.2 remains READY; Stage 2G.3 and Stage 3 remain HELD.

`NO_COMMIT_REQUIRED`
