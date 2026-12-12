# Environment

- Benchmark date: 2026-07-22 (Asia/Shanghai)
- OS: Windows 10 Home China, version 2009, 64-bit
- CPU: 13th Gen Intel(R) Core(TM) i5-13500H; 1 package; 16 logical processors
- Physical memory: 16,907,100,160 bytes (15.74 GiB)
- Python: 3.12.13
- Interpreter: `C:\Users\19088\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe`
- pytest available in that interpreter: 9.1.1
- PyCharm Debug: NO
- Concurrent pytest/main/high-load Python benchmark: NO
- Pre-run process note: one idle inaccessible `python.exe` host stub was visible at 32 KiB and 0 CPU seconds; it was not a pytest/main/benchmark. Each formal benchmark otherwise used one Python process, serially.
- Formal run order: warm-up, 20, 100, 300-request; never parallel.

The PATH-default `.agent-reach-venv` Python lacked project dependencies and was not used. A rejected `matplotlib` install attempt made no changes; read-only source inspection confirmed `evaluation.py` uses Pillow rather than matplotlib, and the bundled interpreter completed the real main normally.
