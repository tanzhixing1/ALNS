from __future__ import annotations

import importlib.util
import json
import pickle
from pathlib import Path


HERE = Path(__file__).resolve().parent
STAGE2G0 = HERE.parent / "stage2g0_regret_performance_contract" / "stage2g0_audit_probe.py"
FIXTURE = HERE / "raw" / "heavy_fixture.pkl"
OUTPUT = HERE / "raw" / "heavy_candidate_detailed.json"


def main() -> None:
    spec = importlib.util.spec_from_file_location("stage2g0_shared_timer", STAGE2G0)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load frozen Stage 2G.0 detailed timer")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with FIXTURE.open("rb") as handle:
        fixture = pickle.load(handle)
    payload, _ = module.run_regret_variant(
        fixture["state"],
        fixture["rng_state"],
        fixture["data"],
        fixture["config"],
        detailed=True,
    )
    OUTPUT.write_text(
        json.dumps(module.safe(payload), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps({"output": str(OUTPUT), "wall_seconds": payload["wall_seconds"]}))


if __name__ == "__main__":
    main()
