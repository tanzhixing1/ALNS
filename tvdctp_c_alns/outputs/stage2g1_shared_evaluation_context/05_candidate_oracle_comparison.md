# Per-candidate Oracle Comparison

- Heavy exact candidates: **17,743**.
- Candidate identity/business fingerprint/objective/checker/ordered-violations mismatches: **0**.
- Formal timing fact mismatches: **0**.
- Raw timing-dict diagnostic mismatches: **4**; all four are only `timing_iterations` changing from baseline second-recompute `6` to shared first-compute `5`.
- Route-node times, sortie times, synchronization, waiting, carrier/physical routes, recovery events and fixed-point values are exact.

`timing_iterations` is an execution-count diagnostic, not a business timing result. The complete machine comparison is in `05a`.
