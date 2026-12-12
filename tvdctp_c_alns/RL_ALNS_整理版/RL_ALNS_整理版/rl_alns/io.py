"""JSON solution, CSV convergence trace and aggregate experiment output."""

import csv
import json
from pathlib import Path


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


def write_csv(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8-sig")
        return
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def export_result(result, path, config, mode):
    path = Path(path)
    summary = result.summary()
    write_json(path.with_suffix(".json"), {"instance": str(result.best.data.path),
               "instance_summary": result.best.data.summary(), "search_config": vars(config),
               "rl_mode": mode, "result": summary, "routes": result.best.routes})
    write_csv(path.with_suffix(".csv"), result.history)
    return summary
