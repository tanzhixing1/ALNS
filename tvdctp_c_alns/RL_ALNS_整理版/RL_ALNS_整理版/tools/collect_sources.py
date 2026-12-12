"""Reproduce the source/data inventory without changing the original directory."""

import hashlib
import json
import shutil
from collections import Counter
from pathlib import Path


def collect(source: Path, destination: Path):
    source, destination = source.resolve(), destination.resolve()
    records, seen, counts = [], {}, Counter()
    for file in sorted(source.rglob("*")):
        if not file.is_file() or any(p in {"__pycache__", ".idea", "cache"}
                                     for p in file.relative_to(source).parts):
            continue
        rel = file.relative_to(source)
        digest = hashlib.sha256(file.read_bytes()).hexdigest()
        record = {"source": rel.as_posix(), "sha256": digest, "bytes": file.stat().st_size}
        if file.suffix == ".py":
            target = destination / "archive" / "original_code" / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(file, target)
            record.update(kind="original_python", copied_to=target.relative_to(destination).as_posix())
        elif file.suffix == ".json":
            try:
                data = json.loads(file.read_text(encoding="utf-8-sig"))
            except (ValueError, UnicodeError):
                record["kind"] = "invalid_json"
                records.append(record)
                counts[record["kind"]] += 1
                continue
            if isinstance(data, dict) and {"nodes", "orders", "parameters"} <= data.keys():
                record["kind"] = "instance"
                record["customers"] = len(data.get("customers_id", []))
                if digest in seen:
                    record["duplicate_of"] = seen[digest]
                else:
                    target = destination / "data" / "original" / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(file, target)
                    seen[digest] = target.relative_to(destination).as_posix()
                record["copied_to"] = seen[digest]
            elif isinstance(data, dict) and "destroy_weights" in data:
                record["kind"] = "alns_weight_log"
            else:
                record["kind"] = "other_json"
        elif file.suffix == ".txt" and "[PARAMETERS]" in file.read_text(encoding="utf-8-sig", errors="replace"):
            record["kind"] = "complex_vrp_txt"
            target = destination / "data" / "original_txt" / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(file, target)
            record["copied_to"] = target.relative_to(destination).as_posix()
        else:
            record["kind"] = "historical_result_or_other"
        counts[record["kind"]] += 1
        records.append(record)
    report = {"source_directory": str(source), "counts": dict(counts),
              "unique_instances": len(seen), "files": records}
    out = destination / "docs" / "source_inventory.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"counts": dict(counts), "unique_instances": len(seen)}, ensure_ascii=False))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    collect(args.source, args.destination)
