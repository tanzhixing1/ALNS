"""Quick entry: python main.py [solve|train|compare|batch|inspect] ..."""

import sys
from rl_alns.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:] or ["solve", "--iterations", "100"]))
