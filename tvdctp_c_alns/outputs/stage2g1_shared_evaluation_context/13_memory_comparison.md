# Memory Comparison

Same-fixture paired process sampling:

| Metric | Baseline | Candidate | Change |
|---|---:|---:|---:|
| Peak private | 1,980,301,312 | 1,190,133,760 | -39.90% |
| Peak working set | 1,449,455,616 | 662,364,160 | -54.30% |

The immutable Context is released per candidate and does not accumulate. Memory gate (no more than +10% private): **PASS**.
