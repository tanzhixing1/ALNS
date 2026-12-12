# Context Ownership and Staleness Contract

1. Context owner is the exact candidate object, verified by weak reference and
   object identity; object-id reuse cannot silently pass.
2. Data and config identities must match the build inputs.
3. The post-timing business signature is immutable and revalidated by every
   formal objective/checker consumer. Business mutation raises a dedicated
   `EvaluationContextError` before cached/derived facts are read.
4. Timing is recursively frozen, so callers cannot mutate shared results.
5. The hot API owns a one-shot session; reuse after the completed objective →
   checker evaluation fails fast.
6. Context is never attached to State, metadata, timing, current, best, solver
   history, removal context, or a global/thread-local cache.

Negative tests cover wrong candidate, business mutation after build, completed
session reuse, immutable nested timing and absence from State/current/best.
