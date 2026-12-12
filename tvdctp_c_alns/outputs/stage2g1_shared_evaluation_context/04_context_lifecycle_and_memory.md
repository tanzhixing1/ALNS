# Context Lifecycle and Memory

- Contexts built in heavy: **17,743**; peak active: **1**; active at repair end: **0**; closed: **17,743**.
- Lifecycle: materialized candidate → build immutable Context → objective → canonical checker → close → release.
- Context is absent from State fields/metadata, current, best, history, removal context and signatures.
- Weak-owner/no-cycle and completed-session reuse tests pass.
- Paired heavy private peak: baseline `1,980,301,312` bytes; candidate `1,190,133,760` bytes; change **-39.90%**.
- Paired working-set peak: baseline `1,449,455,616`; candidate `662,364,160` bytes.

Decision: **LIFECYCLE PASS — MEMORY GATE PASS**.
