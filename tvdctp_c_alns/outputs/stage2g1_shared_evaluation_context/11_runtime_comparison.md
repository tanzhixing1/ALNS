# Runtime Comparison

Warm-up: one complete Oracle run per version. Official heavy order was B/C/C/B/B/C; final candidate was remeasured after the last cache-safety edit.

| Fixture | Baseline median | Candidate median | Improvement | Baseline P95 | Candidate P95 |
|---|---:|---:|---:|---:|---:|
| Heavy Regret | 109.692015s | 92.550483s | **15.63%** | 110.222605s | 92.609088s |
| Solver | 3.779081s | 2.530706s | **33.03%** | 4.211278s | 2.665266s |

Current detailed observer: generation `16.368425s`; hard prefilter `10.959342s`; exact scoring `87.385534s`; State.copy `22.170850s/17,786`; timing `25.823321s/17,826`; objective `31.093179s inclusive/11.334966s exclusive`; checker `17.211442s inclusive/13.257993s exclusive`; signature `10.553674s`; sorting `0.192512s`; selected commit `0.00003920s`.

Inclusive timings overlap and must not be summed.
