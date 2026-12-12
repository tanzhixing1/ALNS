# Iteration Runtime Comparison

| Requested | Actual | Early stop | Wall min | Solver min | Wall sec/actual | Regret calls | Regret min | Regret share | Best objective | Feasible |
|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---|
| 20 | 20 | NO | 5.437 | 5.431 | 16.311 | 5 | 4.545 | 83.686% | 1123.110179 | True |
| 100 | 100 | NO | 45.700 | 44.003 | 27.420 | 28 | 40.760 | 92.632% | 1070.937443 | True |
| 300 | 161 | YES | 91.985 | 81.393 | 34.280 | 52 | 77.800 | 95.585% | 1070.937443 | True |

- 20→100: requested iterations ×5; actual iterations ×5; measured wall ×8.405; solver ×8.102; Regret calls 5→28 and Regret total ×8.968.
- 100→300 request: actual iterations 100→161 (×1.61), because max-no-improve early stop fired; wall ×2.013, solver ×1.850, Regret calls 28→52.
- Runtime is **not approximately linear** over these single runs. Wall seconds/actual iteration changed from 16.311 to 27.420 to 34.280.
- Primary cause: Regret selection count and the candidate/State complexity of each selected Regret action. The distribution is long-tailed (100-run max 572.661 s; 161-run max 717.466 s), while interpreter teardown and independent-process load add outer-wall variance.
- Best objective improved from 1123.110179 at 20 iterations to 1070.937443 by 100, then remained unchanged through the 161-iteration early stop. This is not a global-optimum claim.

ALNS iterations do not have equal cost. A 20-iteration wall cannot be linearly extrapolated to 300; Regret frequency and the complexity of the current State materially affect total time.
