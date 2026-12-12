# Regret Runtime Breakdown

The fixed paper registry maps Regret to actions 2 (Random), 6 (Greedy), 10 (Related), and 14 (Cascade).

## Requested 20 / actual 20

| Action | Destroy x Regret | Calls | Total s | Mean s | P50 s | P90 s | P95 s | Max s |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 2 | Random x Regret | 3 | 230.232 | 76.744 | 60.837 | 107.755 | 113.619 | 119.484 |
| 6 | Greedy x Regret | 1 | 13.150 | 13.150 | 13.150 | 13.150 | 13.150 | 13.150 |
| 10 | Related x Regret | 1 | 29.316 | 29.316 | 29.316 | 29.316 | 29.316 | 29.316 |
| 14 | Cascade x Regret | 0 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |

Overall calls=5, total=272.698668 s, share=83.6858% of solver.
Slowest call: action 2, iteration 10, 119.483888 s, unassigned_before=7, candidates=32718.

## Requested 100 / actual 100

| Action | Destroy x Regret | Calls | Total s | Mean s | P50 s | P90 s | P95 s | Max s |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 2 | Random x Regret | 12 | 1328.003 | 110.667 | 54.633 | 147.536 | 340.620 | 572.661 |
| 6 | Greedy x Regret | 6 | 125.800 | 20.967 | 8.514 | 48.319 | 67.934 | 87.550 |
| 10 | Related x Regret | 4 | 150.243 | 37.561 | 29.666 | 60.375 | 66.831 | 73.286 |
| 14 | Cascade x Regret | 6 | 841.584 | 140.264 | 167.522 | 212.526 | 226.318 | 240.111 |

Overall calls=28, total=2445.629074 s, share=92.6322% of solver.
Slowest call: action 2, iteration 10, 572.660522 s, unassigned_before=7, candidates=32718.

## Requested 300 / actual 161

| Action | Destroy x Regret | Calls | Total s | Mean s | P50 s | P90 s | P95 s | Max s |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 2 | Random x Regret | 16 | 1621.696 | 101.356 | 94.539 | 178.291 | 218.111 | 308.458 |
| 6 | Greedy x Regret | 13 | 175.250 | 13.481 | 8.706 | 14.963 | 32.894 | 59.727 |
| 10 | Related x Regret | 10 | 435.789 | 43.579 | 33.948 | 62.551 | 99.316 | 136.081 |
| 14 | Cascade x Regret | 13 | 2435.250 | 187.327 | 134.417 | 372.712 | 530.261 | 717.466 |

Overall calls=52, total=4667.985527 s, share=95.5853% of solver.
Slowest call: action 14, iteration 120, 717.465855 s, unassigned_before=13, candidates=28095.
