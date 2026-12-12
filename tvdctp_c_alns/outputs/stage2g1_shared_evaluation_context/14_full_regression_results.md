# Full Regression Results

- Context + Stage 2C focused: 29 passed.
- Expanded contract-focused set: 274 passed, 1 deselected, 5 existing warnings.
- Non-medium: 302 passed, 1 deselected, 5 existing warnings.
- Medium first attempt: outer 15-minute command timeout, no assertion failure.
- Medium official rerun: 1 passed in 1216.20 s.
- Final complete command `python -m pytest tests -q`: **303 passed, 5 warnings in 1456.49 s**, zero failures.
- Frozen 294/294 nodes therefore remain passing; nine new Context nodes also pass.
- Default/explicit paper-mode small main smoke: PASS and semantically identical.

`pytest` was run and passed.
