# CLI and Warm-up

`main.py --help` confirmed the formal spelling is `--operator-mode {paper_mode,extended_mode}`. Every formal command explicitly passed `--operator-mode paper_mode`; `--operator_mode` was not used.

The source registry was inspected, not reconstructed from memory:

- paper destroy operators: 4
- paper repair operators: 4
- paper action count: 16
- paper action IDs: 0 through 15
- registry fingerprint: `08a24ddd74d3d05577f7673df93d8f302b78f3f65d806c91d19e5a67c55d71a1`
- Regret action IDs: 2, 6, 10, 14

Warm-up used the real `main.py` with 10 orders/customers, 1 container, 2 transshipments, 2 iterations, seed 42, and explicit paper mode. It exited 0, produced readable output, reported objective 814.754686, `Feasible=True`, no violations, and no Context exception. Its 1.144-second outer runtime is excluded from all benchmark results.
