# Call-count and Derived-execution Comparison

- Raw/hard-feasible/State.copy: `32,718` / `17,743` / `17,786` in both versions.
- Objective business calls: `17,784` / `17,784`.
- Canonical checker logical calls: frozen clean contract `17,792`; final detailed candidate `17,792`. The legacy baseline profile can vary by one under object-id cache reuse; candidate Context path does not.
- Timing logical requests: baseline median `35,484`; candidate median `35,569`.
- Timing actual executions: `35,437` → `17,812` (**49.74% reduction**).
- Context hits/builds: `17,743 / 17,743`; peak active `1`; active at end `0`.
- Signature calls are not optimized and remain about 71k: **SIGNATURE OPTIMIZATION DEFERRED**.
