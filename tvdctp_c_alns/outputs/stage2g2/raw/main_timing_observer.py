from __future__ import annotations

import atexit
import json
import sys
import time

import main


origin = time.perf_counter()
markers: dict[str, float] = {}
production_run = main.run_c_alns
production_evaluate = main.evaluate_and_save


def observed_run(data, config):
    markers["solver_started"] = time.perf_counter() - origin
    result = production_run(data, config)
    markers["solver_returned"] = time.perf_counter() - origin
    print("STAGE2G2_T2=" + json.dumps(markers, sort_keys=True), flush=True)
    return result


def observed_evaluate(result, data, config):
    metrics = production_evaluate(result, data, config)
    markers["output_finished"] = time.perf_counter() - origin
    print("STAGE2G2_T3=" + json.dumps(markers, sort_keys=True), flush=True)
    return metrics


def shutdown_started():
    markers["interpreter_shutdown_started"] = time.perf_counter() - origin
    print("STAGE2G2_SHUTDOWN=" + json.dumps(markers, sort_keys=True), flush=True)


main.run_c_alns = observed_run
main.evaluate_and_save = observed_evaluate
atexit.register(shutdown_started)

sys.argv = [
    "main.py",
    "--num_orders",
    "20",
    "--num_customers",
    "20",
    "--num_transshipments",
    "2",
    "--num_containers",
    "2",
    "--iterations",
    "100",
    "--max_no_improve",
    "100",
    "--early_stop",
    "true",
    "--seed",
    "42",
    "--operator-mode",
    "paper_mode",
    "--output_dir",
    "outputs/stage2g2/raw/main100",
]
main.main()
markers["main_returned"] = time.perf_counter() - origin
print("STAGE2G2_T4=" + json.dumps(markers, sort_keys=True), flush=True)
