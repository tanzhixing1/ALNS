# Stage 2G.3R Fast Regret Top-100 Result

Commit: `8233690` (`perf: add top-k fast regret mode`)

## A. Implementation

- Fast Regret: generate and hard-prefilter the complete candidate population,
  rank every customer's survivors by Stage 2G.3Q Local Cost plus deterministic
  complete-identity tie-break, then exact-evaluate only that customer's first
  100 candidates.
- K: 100
- shortlist scope: per customer
- explicit opt-in: yes, via `extended_mode + topk`
- default: `paper_mode + full`
- paper-mode Full True Regret-2 changed: no
- candidate generation or hard prefilter changed: no

## B. Heavy Regret

| Metric | Full | Fast Top-100 | Change |
| --- | ---: | ---: | ---: |
| raw attempts | 32,718 | 32,718 | unchanged |
| prefilter survivors | 17,743 | 17,743 | unchanged |
| shortlist / exact evaluations | 17,743 | 2,606 | -85.313% |
| wall seconds | 52.645 | 16.521 | -68.618%, 3.187x |
| timing executions | 17,811 | 2,674 | -84.987% |
| checker calls | 17,792 | 2,655 | -85.078% |
| signature calls | 71,144 | 10,596 | -85.106% |
| objective calls | 17,785 | 2,648 | -85.111% |
| peak private bytes | 1,186,586,624 | 807,649,280 | -31.935% |

Both modes returned objective `1128.0529725913307`, feasible `True`, no
violations, identical selected customers, identical first/second/Regret
decision digest, identical returned fingerprint, and unchanged RNG.

## C. Real Main - 100 requested, seed 42

| Metric | Full historical | Fast Top-100 |
| --- | ---: | ---: |
| actual iterations | 100 | 100 |
| solver seconds | 739.768 | 557.766 |
| solver minutes | 12.329 | 9.296 |
| wall seconds | 739.924 | 563.949 |
| wall minutes | 12.332 | 9.399 |
| Regret calls | 28 | 29 |
| best objective | 1070.9374426979527 | 1058.2097204102756 |
| feasible | True | True |

- solver reduction: 24.603%; speedup: 1.326x
- wall reduction: 23.783%; speedup: 1.312x
- objective difference: -12.7277222876771
- objective gap: -1.188466% (Fast is better)
- direct answer: Full is about 12.33 minutes wall; Fast Top-100 is about
  9.40 minutes wall.

Fast uses the explicitly required engineering boundary
`extended_mode + topk`; therefore the real-solver quality/search-trajectory
comparison also includes the approved extended action catalog. Heavy and
focused fixture comparisons isolate the shortlist itself.

## D. Real Main - 300 requested, seed 42

| Metric | Full historical | Fast Top-100 |
| --- | ---: | ---: |
| requested | 300 | 300 |
| actual iterations | 161 | 144 |
| early stop | yes | yes |
| reason | no-improve=100 | no-improve=100 |
| solver seconds | 1654.283 | 860.534 |
| solver minutes | 27.571 | 14.342 |
| wall seconds | 1683.460 | 870.623 |
| wall minutes | 28.058 | 14.510 |
| Regret calls | 52 | 53 |
| best objective | 1070.9374426979527 | 1058.2097204102756 |
| feasible | True | True |

- solver speedup: 1.922x
- wall speedup: 1.934x
- wall reduction: 48.284%
- objective gap: -1.188466%
- violations: none

## E. Multi-seed quality - 100 requested

| Seed | Full best | Fast best | Gap | Solver speedup | Wall speedup | Feasible |
| ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 42 | 1070.937443 | 1058.209720 | -1.1885% | 1.326x | 1.312x | both |
| 7 | 1247.374401 | 1016.097853 | -18.5411% | 1.090x | 1.093x | both |
| 14 | 938.709897 | 997.851935 | +6.3004% | 1.063x | 1.066x | both |

- mean gap: -4.4764%
- median gap: -1.1885%
- best gap: -18.5411%
- worst gap: +6.3004%
- feasible rate: 100%
- mean solver speedup: 1.160x
- mean wall speedup: 1.157x
- engineering quality classification: Risky, because worst gap exceeds 3%

## F. Paper-mode protection

- default and explicit paper configurations remain Full True Regret-2
- paper mode rejects `topk` instead of silently falling back
- Full candidate list identity and ordering remain untouched
- candidate identities, first/second, Regret and selected move regressions pass
- RNG, action history, objective and final state regressions pass
- fixed paper objective: `868.1389203787976`
- fixed paper state fingerprint:
  `466019bd52912a9d87bf5e8cff636274084941d2587be1e1dc0f1c76a439eec4`
- paper registry fingerprint:
  `08a24ddd74d3d05577f7673df93d8f302b78f3f65d806c91d19e5a67c55d71a1`

## G. Tests

- focused suite: 98 passed
- compatibility-fix targeted recheck: 11 passed
- full pytest: 318 passed, 0 failed, 5 expected warnings

## H. Decision

- implementation and correctness gates: pass
- Heavy performance gate: pass
- final feasibility: pass, 100%
- quality stability gate: risky; seed 14 loses 6.3004%
- Fast Top-100 production-default adoption: reject
- retain as explicit experimental engineering mode: yes
- paper mode: unchanged
- next measured bottleneck candidate: complete candidate generation and hard
  prefilter work, which Top-100 intentionally leaves unchanged; reprofile in a
  separate stage before choosing another optimization.
- no Incremental Timing, checker optimization, or PPO/RL work was entered.
