from __future__ import annotations

import atexit
import json
import sys
import time
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parents[3]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

import main


origin = time.perf_counter()
markers: dict[str, float] = {}
production_run = main.run_c_alns
production_evaluate = main.evaluate_and_save


def observed_run(data, config):
    markers["solver_started"] = time.perf_counter() - origin
    result = production_run(data, config)
    markers["solver_returned"] = time.perf_counter() - origin
    print("STAGE2G2R_T2=" + json.dumps(markers, sort_keys=True), flush=True)
    return result


def observed_evaluate(result, data, config):
    metrics = production_evaluate(result, data, config)
    markers["output_finished"] = time.perf_counter() - origin
    print("STAGE2G2R_T3=" + json.dumps(markers, sort_keys=True), flush=True)
    return metrics


def shutdown_started():
    markers["interpreter_shutdown_started"] = time.perf_counter() - origin
    print(
        "STAGE2G2R_SHUTDOWN=" + json.dumps(markers, sort_keys=True),
        flush=True,
    )


main.run_c_alns = observed_run
main.evaluate_and_save = observed_evaluate
atexit.register(shutdown_started)

sys.argv = [
    "main.py",
    "--num_orders",
    "20",
    "--num_customers",
    "20",
    "--num_containers",
    "2",
    "--num_transshipments",
    "2",
    "--iterations",
    "300",
    "--seed",
    "42",
    "--operator-mode",
    "paper_mode",
    "--output_dir",
    "outputs/stage2g2_reprofile/main_300_seed42",
]
main.main()
markers["main_returned"] = time.perf_counter() - origin
print("STAGE2G2R_T4=" + json.dumps(markers, sort_keys=True), flush=True)
