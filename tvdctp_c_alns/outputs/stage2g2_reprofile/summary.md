# Stage 2G.2 Post-Optimization Reprofile

Measurement target: `62af9203e05a9531f69ec526ee7289d97527afb6`

This run was profile-and-benchmark only. No production code, test code, or tracked
file was changed, and no commit was created.

## A. Git

- HEAD: `62af9203e05a9531f69ec526ee7289d97527afb6`
- HEAD subject: `perf: reduce regret candidate state copying`
- tracked diff before profiling: 0
- staged diff before profiling: 0
- production changed: NO
- tests changed: NO
- commit: NO

## B. Heavy Regret

The current Heavy fixture fingerprint is
`322c9cbceb26cde7319950e575dd3e8a26574643d143036715bedd9f88ad1a17`.
Three uninstrumented control runs took 52.689157 s, 52.786289 s, and
52.197722 s; the median used below is **52.689157 s**.

Candidate scale:

- raw candidate attempts: 32,718
- van raw candidates: 204
- drone raw candidates: 32,514
- hard-prefilter rejected: 14,975
- exact evaluated candidates: 17,743
- feasible van candidates: 112
- feasible drone candidates: 17,631
- rejection breakdown: downstream time window 4,967; drone carrier 6,985;
  drone endurance 2,056; sortie order 51; time window 916

The candidate counts exactly match the Stage 2G.0 historical fixture values.

Copy/materialization:

- selective materialization: 17,770 calls; estimated 1.436 s
- full `State.copy`: 16 calls; measured 0.0196 s in the detailed run
- full deep-copy operations: 112
- selective deep-copy operations: 17,770

Evaluation and traversal:

- `compute_timing` requests: 35,563
- `compute_timing` actual executions: 17,809
- evaluation-context timing hits: 17,743
- timing inclusive: 22.506 s instrumented; 17.014 s normalized to the
  uninstrumented Heavy wall
- timing exclusive: 20.702 s instrumented; 15.651 s normalized
- objective business calls: 17,785
- objective exclusive: 3.205 s instrumented; 2.423 s normalized
- canonical checker calls: 17,790
- checker exclusive: 12.221 s instrumented; 9.239 s normalized
- state-signature traversal: 71,138 calls; 7.277 s uninstrumented median
- candidate identity/dedup traversal: approximately 2.543 s normalized
- physical-route derivations: 17,809
- carrier/sortie derivations: 17,809
- structural derivation absolute time could not be isolated without strong
  profiler distortion. The structural cProfile confirms that sortie-event and
  van-timeline construction are the dominant descendants of `compute_timing`;
  their time is already included in timing above and must not be added again.

Candidate pipeline:

- candidate generation exclusive: approximately 2.011 s normalized
- candidate generation inclusive: approximately 12.185 s normalized; this
  overlaps hard-prefilter and identity work
- drone hard-prefilter exclusive body: approximately 3.264 s normalized
- local physical/carrier check beneath the prefilter: approximately 4.679 s
  normalized
- hard-prefilter inclusive: approximately 7.943 s normalized
- exact-scoring orchestration/context construction exclusive: approximately
  3.837 s normalized
- sorting/tie-break/selection: 0.172 s uninstrumented median
- final selected-move commit: 6 calls; 0.000036 s in the detailed run

Memory:

- peak private memory: 1,187,549,184 bytes (1.106 GiB)
- peak working set: 659,664,896 bytes (629.1 MiB)

Timing method note: fine-grained Python wrappers increased the Heavy wall from
52.689 s to 69.694 s. Wrapper-exclusive values above are therefore also shown
after normalization by 0.756002. Inclusive values overlap and must not be
summed. The 183.078 s cProfile run was used only to validate call structure,
not as production-speed timing.

Instrumentation integrity:

- all three controls and the detailed instrumented run returned objective
  `1128.0529725913307`
- checker result: `True`; violations: `[]`
- returned-state fingerprint:
  `741fe198e7836553136b109eb7890eef13983044aa28608c7f8b9e90745b6f45`
- selected customers: `[16, 23, 22, 24, 7, 13]`
- selected-move digest:
  `6c998f4c62f088955d906ee306d9ef34aaa0a0d0244f9103c10675edb955b944`
- candidate counts and RNG-before/RNG-after digests were identical

## C. Current bottleneck ranking

These rankings use exclusive or explicitly grouped work. Inclusive candidate
generation is not double-counted.

1. Timing/propagation: approximately 15.651 s exclusive
2. Signature/identity traversal: approximately 9.820 s grouped
3. Canonical checker: approximately 9.239 s exclusive
4. Hard-prefilter physical/carrier work: approximately 7.943 s inclusive
   within the prefilter
5. Exact-scoring/context orchestration plus objective business work:
   approximately 6.260 s exclusive grouped

Below those are candidate enumeration itself (approximately 2.011 s
exclusive), selective materialization (approximately 1.436 s), sorting
(0.172 s), full state copy (0.0196 s), and final commit (negligible).

## D. Compared with previous stages

- Stage 2G.0 / pre-2G.1 Heavy: approximately 109.69 s
- Stage 2G.1 Heavy: approximately 92.55 s
- Stage 2G.2 known Heavy baseline: 52.814666 s
- Stage 2G.2R current measured median: 52.689157 s
- reduction from pre-2G.1: approximately 51.96%
- speedup from pre-2G.1: approximately 2.08x
- current measurement versus the known 52.814666 s baseline: 0.24% faster,
  effectively consistent

`State.copy` is no longer a principal bottleneck: only 16 full copies and
about 0.0196 s remain. Duplicate timing within objective/checker is also no
longer the principal issue: 17,743 context hits avoid the duplicate work.
However, every exact candidate still drives approximately one actual full
timing execution, so timing/propagation itself is now the largest target.

## E. 300-request main

Business arguments:

- orders/customers/containers/transshipments: 20 / 20 / 2 / 2
- seed: 42
- operator mode: `paper_mode`
- requested iterations: 300

Observed result:

- actual iterations: 161
- early stop: YES
- reason: `no_improve_counter = 100`
- solver time: 1,654.282916 s = 27.571 min
- process wall: 1,683.459897 s = 28.058 min = 0.4676 h
- solver seconds / actual iteration: 10.275
- wall seconds / actual iteration: 10.456
- Regret repair calls: 52
- Regret calls / actual iterations: 32.30%
- best objective: `1070.9374426979527`
- feasible: `True`
- time-window violations: 0
- violations: `[]`
- exit code: 0
- output directory: `outputs/stage2g2_reprofile/main_300_seed42`

Lifecycle markers:

- solver returned to output finished: 0.341 s
- output finished to `main()` returned: 0.044 s
- `main()` returned to interpreter-shutdown start: 0.002 s
- interpreter-shutdown start to process exit: approximately 28.767 s

Thus output generation is fast, but a measurable approximately 28.8-second
interpreter-exit lag remains. It is included in the reported process wall.

Sanity check:

- all 161 history rows use `paper_mode`
- observed action IDs are exactly 0 through 15, the legal fixed 4 x 4 paper
  action table
- registry fingerprint is constant:
  `08a24ddd74d3d05577f7673df93d8f302b78f3f65d806c91d19e5a67c55d71a1`
- last history row agrees with the saved best objective, feasibility, and
  violations

This is a **300-request** duration, not a complete 300-iteration duration:
early stopping ended the run after 161 iterations.

## F. Old vs current main

Old Stage 2G.1 300-request run:

- actual iterations: 161
- solver: 2,902.196 s = 48.370 min
- wall: at least 4,164.652 s = at least 69.411 min

Current post-2G.2 300-request run:

- actual iterations: 161
- solver: 1,654.283 s = 27.571 min
- wall: 1,683.460 s = 28.058 min

Comparison:

- solver reduction: 42.999%; speedup: 1.754x
- wall reduction: at least 59.577%; speedup: at least 2.474x
- both runs stopped at the same 161 iterations; the current best objective is
  `1070.9374426979527`

## G. Direct answers and recommendation

1. A current 20-customer x 2-container x 300-request run needs about
   **28.06 minutes process wall** on this machine.
2. It actually ran **161 iterations**, then stopped at 100 consecutive
   non-improving iterations.
3. Heavy Regret is chiefly spending time in exact-candidate timing/propagation,
   followed by signature/identity traversal and the canonical checker.
4. Full `State.copy` is not worth another primary optimization pass.
5. The next main optimization target should be exact incremental timing.
6. Stage 2G.3A should recompute only the exact affected timing closure after a
   candidate move: affected van-route suffixes plus dependent launch/recovery,
   sortie, carrier, and synchronization structures. It should reuse the
   immutable candidate evaluation context, keep a full-timing fallback, and
   prove exact equality for candidate counts, objective, checker result,
   selected move/tie-break, RNG, and returned state. No Stage 2G.3A code was
   implemented in this audit.

Final recommendation:

- `STAGE 2G.3A TARGET = Exact Incremental Timing`
- `WHY = timing/propagation remains the largest measured exclusive Heavy cost,
  while full State.copy and duplicate objective/checker timing have already
  been reduced out of the primary bottleneck`

