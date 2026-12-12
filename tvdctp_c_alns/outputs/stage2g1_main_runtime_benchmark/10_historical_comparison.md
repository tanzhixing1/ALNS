# Historical Stage 2E.1 Comparison

Historical evidence was checked before any speedup claim:

- Historical commit: `760e3bc445b04fd2673c81774c90d30422f890df`
- Historical configuration: 20 orders, 20 customers, 2 containers, 2 transshipments, seed 42, explicit paper mode
- Historical requested/actual: 80/80; early stop not triggered
- Historical external wall: 2776.331018 s
- Historical solver: 2075.463097 s
- Historical timing scope: true `main.py` process wall plus solver-reported runtime; no persisted phase breakdown
- Current commit: `0a92facae24bf8e1a06d57c3585e122b5d58c21c`
- Current runs: 20/20, 100/100, and 300 requested / 161 actual early stop

Counts, seed, and mode match, but the commit, actual iteration count, run length, observer, and outer teardown scope do not all match. Therefore:

**HISTORICAL REFERENCE ONLY — NOT AN APPLES-TO-APPLES SPEEDUP.**

No Stage 2G.1 main-level speedup percentage is claimed. The Stage 2G.1 Heavy Regret microbenchmark improvement (15.63%) is not transferred to main runtime.
