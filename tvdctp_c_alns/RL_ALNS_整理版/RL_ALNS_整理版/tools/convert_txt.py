"""Convert original sectioned Complex-VRP TXT files to the unified JSON schema.

No file is written until the complete TXT has been parsed. Container references
are resolved in a second pass, so section row order cannot silently drop orders.
Vehicle counts and source parameters are retained as provenance, not fleet limits.
"""

import argparse
import json
from pathlib import Path


def convert(lines):
    data = {"depot_id": [], "trailer_depot_id": [], "ports_id": [], "hub_id": [],
            "customers_id": [], "nodes": {}, "parameters": {}, "containers": {},
            "orders": {"delivery": {}, "pickup": {}}, "source_parameters": {}, "source_vehicle_counts": {}}
    section, pending = None, []
    fields = {"Tractor": ("unit_transportation_cost", "fixed fee", "speed", "maximum_driving_distance"),
              "Trailer": ("fixed fee", "maximum_driving_distance"),
              "Vehicle": ("unit_transportation_cost", "fixed fee", "speed", "load_capacity", "maximum_driving_distance"),
              "Drone": ("unit_transportation_cost", "fixed fee", "speed", "load_capacity", "maximum_driving_distance", "battery_capacity")}
    infrastructure = {"TRACTOR_DEPOT": "depot_id", "TRAILER_DEPOT": "trailer_depot_id", "PORT": "ports_id", "HUB": "hub_id"}
    for number, line in enumerate(lines, 1):
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            if section not in {"PARAMETERS", "INFRASTRUCTURE", *fields}:
                raise ValueError(f"Line {number}: unsupported section {section}")
            continue
        parts = line.split()
        try:
            if section == "PARAMETERS":
                key, value = parts
                data["source_parameters"][key] = value
            elif section in fields:
                values = list(map(float, parts))
                if len(values) != len(fields[section])+1:
                    raise ValueError("Wrong number of vehicle columns")
                name = "Truck" if section == "Vehicle" else section
                data["parameters"][name] = dict(zip(fields[section], values[1:]))
                data["source_vehicle_counts"][name] = int(values[0])
            elif section == "INFRASTRUCTURE":
                kind = parts[0]
                if kind in infrastructure:
                    node = int(parts[1])
                    data[infrastructure[kind]].append(node)
                    data["nodes"][str(node)] = list(map(float, parts[3:5]))
                elif kind == "CUS":
                    _, node, oid, x, y, weight, service, earliest, latest, floor = parts
                    data["nodes"][node] = [float(x), float(y)]
                    data["customers_id"].append(int(node))
                    if oid in data["orders"]["delivery"]:
                        raise ValueError("Duplicate order ID")
                    data["orders"]["delivery"][oid] = {"destination": int(node), "weight": float(weight),
                                      "service_time": float(service), "time_window": [float(earliest), float(latest)], "floor": int(floor)}
                elif kind.startswith("CT_"):
                    pending.append(parts)
                else:
                    raise ValueError(f"Unsupported infrastructure row {kind}")
            else:
                raise ValueError("Missing section header")
        except (ValueError, IndexError) as exc:
            raise ValueError(f"Line {number}: {exc}") from exc
    for parts in pending:
        if len(parts) != 9:
            raise ValueError("Expected 9 columns in container row")
        cid, capacity, host, host_type, origin, x, y, order_list, service = parts
        if cid in data["containers"]:
            raise ValueError(f"Duplicate container {cid}")
        orders = order_list.split(",")
        if any(oid not in data["orders"]["delivery"] for oid in orders):
            raise ValueError(f"Unknown order in {cid}")
        data["nodes"].setdefault(origin, [float(x), float(y)])
        data["containers"][cid] = {"origin": int(origin), "orders": orders, "service_time": float(service),
                                   "weight": sum(data["orders"]["delivery"][oid]["weight"] for oid in orders),
                                   "source_capacity": float(capacity)}
    if not data["nodes"] or not data["hub_id"]:
        raise ValueError("TXT must provide nodes and at least one hub")
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--distance-unit", choices=("legacy", "km", "m"), default="legacy")
    parser.add_argument("--speed-unit", choices=("legacy", "km/h", "km/min"), default="legacy")
    parser.add_argument("--range-unit", choices=("legacy", "km", "m"), default="legacy")
    args = parser.parse_args()
    data = convert(args.input.read_text(encoding="utf-8-sig").splitlines())
    data["units"] = {"distance": args.distance_unit, "speed": args.speed_unit, "max_distance": args.range_unit}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(args.output.resolve())
