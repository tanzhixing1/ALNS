from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any


PACKAGE_ROOT = Path(__file__).resolve().parents[2]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

BASE_SCRIPT = (
    PACKAGE_ROOT
    / "outputs"
    / "stage2g2_reprofile"
    / "raw"
    / "reprofile_heavy.py"
)
SPEC = importlib.util.spec_from_file_location("stage2g2r_heavy", BASE_SCRIPT)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"cannot load Heavy benchmark helper: {BASE_SCRIPT}")
heavy = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(heavy)

from config import RegretCandidateMode
from operator_modes import OperatorMode


def install_mode(mode: str) -> None:
    original_fixture = heavy.heavy_fixture

    def configured_fixture() -> tuple[Any, Any, Any]:
        state, data, config = original_fixture()
        if mode == "topk":
            config.alns.operator_mode = OperatorMode.EXTENDED
            config.alns.regret_candidate_mode = RegretCandidateMode.TOPK
            config.alns.regret_top_k = 100
        return state, data, config

    heavy.heavy_fixture = configured_fixture

    original_trace_summary = heavy.trace_summary

    def trace_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
        result = original_trace_summary(rows)
        surviving = sum(int(row["unique_candidate_count"]) for row in rows)
        shortlisted = sum(
            int(
                row.get(
                    "shortlist_candidate_count",
                    row["unique_candidate_count"],
                )
            )
            for row in rows
        )
        result["surviving_candidates"] = surviving
        result["shortlisted_candidates"] = shortlisted
        result["topk_dropped_candidates"] = surviving - shortlisted
        result["exact_evaluated_candidates"] = shortlisted
        return result

    heavy.trace_summary = trace_summary

    original_profile_summary = heavy.profile_summary

    def profile_summary(profile: dict[str, Any]) -> dict[str, Any]:
        result = original_profile_summary(profile)
        for key in (
            "regret_surviving_candidates",
            "regret_shortlisted_candidates",
            "regret_topk_dropped_candidates",
        ):
            result[key] = int(profile.get(key, 0))
        return result

    heavy.profile_summary = profile_summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("full", "topk"))
    parser.add_argument(
        "--detailed",
        action="store_true",
        help="Install nested timers; use the default for unbiased wall time.",
    )
    args = parser.parse_args()
    install_mode(args.mode)
    result = heavy.execute_heavy(
        install_instrumentation=heavy.install_timers if args.detailed else None
    )
    result["candidate_mode"] = args.mode
    result["regret_top_k"] = 100 if args.mode == "topk" else None
    print(
        "STAGE2G3R_JSON="
        + json.dumps(result, ensure_ascii=False, sort_keys=True),
        flush=True,
    )


if __name__ == "__main__":
    main()
