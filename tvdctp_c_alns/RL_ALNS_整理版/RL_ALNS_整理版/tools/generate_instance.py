"""Generate explicit-unit synthetic instances, without a network or map dependency."""

import argparse
import json
import math
import random
from pathlib import Path


def generate(customers=20, seed=0, drone_only_ratio=0.3):
    if customers < 1 or not 0 <= drone_only_ratio <= 1:
        raise ValueError("customers >= 1 and 0 <= drone_only_ratio <= 1 required")
    rng = random.Random(seed)
    root = Path(__file__).resolve().parents[1]
    data = json.loads((root / "data" / "demo.json").read_text(encoding="utf-8"))
    data["description"] = f"Generated synthetic benchmark; seed={seed}; customers={customers}"
    data["nodes"] = {k: v for k, v in data["nodes"].items() if int(k) <= 3}
    data["customers_id"] = list(range(4, customers+4))
    data["orders"] = {"delivery": {}, "pickup": {}}
    delivery_ids, total_weight = [], 0
    for i, node in enumerate(data["customers_id"]):
        angle, radius = rng.uniform(0, 2*math.pi), math.sqrt(rng.random())*1.5
        data["nodes"][str(node)] = [0.3+radius*math.cos(angle), radius*math.sin(angle)]
        mode, floor = rng.choice(["delivery", "pickup", "both"]), int(rng.random() < drone_only_ratio)
        for kind in (["delivery", "pickup"] if mode == "both" else [mode]):
            oid = f"{'D' if kind == 'delivery' else 'P'}_{i+1}"
            weight = rng.randint(1, 5)
            data["orders"][kind][oid] = {"destination" if kind == "delivery" else "origin": node,
                                        "weight": weight, "time_window": [0, 480], "service_time": 1, "floor": floor}
            if kind == "delivery":
                delivery_ids.append(oid)
                total_weight += weight
    data["containers"] = {"CT_1": {"origin": 2, "assigned_hub": 3, "orders": delivery_ids,
                                    "service_time": 1, "weight": total_weight}}
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--customers", type=int, default=20)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--drone-only-ratio", type=float, default=0.3)
    parser.add_argument("--output", type=Path, default=Path("data/generated/instance.json"))
    args = parser.parse_args()
    data = generate(args.customers, args.seed, args.drone_only_ratio)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(args.output.resolve())
