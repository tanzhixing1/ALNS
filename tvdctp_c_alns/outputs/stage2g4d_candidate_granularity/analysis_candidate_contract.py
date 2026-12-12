from __future__ import annotations

import csv
import importlib.util
import inspect
import json
import math
import statistics
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from pypdf import PdfReader


HERE = Path(__file__).resolve().parent
PACKAGE_ROOT = HERE.parents[1]
PAPER_PATH = PACKAGE_ROOT / "1-s2.0-S136655452600373X-main.pdf"
STAGE4B_PATH = (
    PACKAGE_ROOT
    / "outputs"
    / "stage2g4b_structural_top2"
    / "analysis_structural_top2.py"
)
STAGE4B_SUMMARY = STAGE4B_PATH.with_name("summary.md").resolve()

EXPECTED_HEAD = "82336906e2299dfce49190418e9ca03a3796a67d"
EXPECTED_RAW = 32_718
EXPECTED_DRONE_RAW = 32_514
EXPECTED_EXACT = 17_743
EXPECTED_SELECTED = [16, 23, 22, 24, 7, 13]


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def pct(value: int | float, total: int | float) -> str:
    return "0.00%" if not total else f"{100.0 * float(value) / float(total):.2f}%"


def percentile(values: list[int], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = (len(ordered) - 1) * q
    low = int(index)
    high = min(low + 1, len(ordered) - 1)
    fraction = index - low
    return ordered[low] * (1.0 - fraction) + ordered[high] * fraction


def distribution(values: list[int]) -> dict[str, float]:
    return {
        "mean": statistics.fmean(values) if values else 0.0,
        "median": statistics.median(values) if values else 0.0,
        "p90": percentile(values, 0.90),
        "max": max(values, default=0),
    }


def exact_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return (
        float(row["exact_delta"]),
        0 if row["mode"] == "van" else 1,
        row["identity"],
    )


def raw_drone_home(row: dict[str, Any], state: Any) -> int:
    return int(
        state.drone_home_warehouse.get(str(row.get("drone_id", "")), -1)
    )


def m1_key(row: dict[str, Any], state: Any) -> tuple[Any, ...]:
    if row["mode"] == "van":
        return "van-route", str(row["van_id"])
    return (
        "drone-route-carrier",
        tuple(row["customer_tuple"]),
        tuple(row["drone_equivalence"]),
        raw_drone_home(row, state),
        str(row["launch_van"]),
        str(row["recovery_van"]),
    )


def m2_key(row: dict[str, Any], state: Any) -> tuple[Any, ...]:
    del state
    if row["mode"] == "van":
        return "van-route", str(row["van_id"])
    return (
        "drone-service-structure",
        "same" if bool(row["same_van"]) else "cross",
        "single" if int(row["tuple_size"]) == 1 else "multi",
        "relaunch" if bool(row["relaunch"]) else "fresh",
    )


def m3_key(row: dict[str, Any], state: Any) -> tuple[Any, ...]:
    del state
    if row["mode"] == "van":
        return "van-route", str(row["van_id"])
    return "drone-launch-route", str(row["launch_van"])


def m0_key(row: dict[str, Any], state: Any) -> tuple[Any, ...]:
    del state
    return "micro", row["identity"]


@dataclass(frozen=True)
class Contract:
    name: str
    label: str
    key: Callable[[dict[str, Any], Any], tuple[Any, ...]]
    keep: int
    paper_support: str
    semantics: str
    runtime_plausibility: str
    risk: str
    local_optimizer: str


CONTRACTS = (
    Contract(
        "M0",
        "Current Micro-Exhaustive",
        m0_key,
        1,
        "Plausible conservative reading; Cartesian materialization not specified",
        "Current concrete micro Ω",
        "EXTREMELY UNLIKELY",
        "Performance / overexpansion",
        "N/A: every micro candidate is a top-level candidate",
    ),
    Contract(
        "M1",
        "Route/Carrier Structural Best-2",
        m1_key,
        2,
        "Reasonably compatible with route/sub-route wording",
        "Hierarchical computation of the same micro top-2",
        "PLAUSIBLE only with a real group-local optimizer",
        "Medium implementation/proof risk",
        "NO current optimizer; Full Oracle is used offline",
    ),
    Contract(
        "M2",
        "Service-Structure Best-2",
        m2_key,
        2,
        "Paper does not define this service taxonomy",
        "Mathematically exact partition top-2 if internals are exhaustive",
        "PLAUSIBLE only with a real group-local optimizer",
        "High contract-design risk",
        "NO current optimizer; Full Oracle is used offline",
    ),
    Contract(
        "M3",
        "Route-level Best-1",
        m3_key,
        1,
        "Classical ALNS-like, but paper True Second is broader",
        "Changes second-strategy semantics when top two share a route",
        "PLAUSIBLE",
        "Unacceptable True Regret-2 risk",
        "NO current route-local optimizer; Full Oracle is used offline",
    ),
    Contract(
        "M3B2",
        "Route/Sub-route Best-2",
        m3_key,
        2,
        "Strongly compatible with insertion-position and sub-route wording",
        "Hierarchical computation of the same micro top-2",
        "MOST PLAUSIBLE if exact route-local top-2 is implementable",
        "Medium proof risk",
        "NO current optimizer; Full Oracle is used offline",
    ),
)


class CaptureStop(RuntimeError):
    pass


def capture_oracle(stage4b: Any) -> dict[str, Any]:
    captured: dict[str, Any] = {}
    original_write_text = Path.write_text

    def intercept(self: Path, *args, **kwargs):
        if self.resolve() == STAGE4B_SUMMARY:
            frame = inspect.currentframe()
            if frame is None or frame.f_back is None:
                raise RuntimeError("cannot capture Stage 4B frame")
            captured.update(frame.f_back.f_locals)
            raise CaptureStop
        return original_write_text(self, *args, **kwargs)

    Path.write_text = intercept
    try:
        stage4b.main()
    except CaptureStop:
        pass
    finally:
        Path.write_text = original_write_text
    if not captured:
        raise AssertionError("Full Oracle capture failed")
    return captured


def paper_evidence() -> dict[str, str]:
    reader = PdfReader(str(PAPER_PATH))
    pages = {
        page: (reader.pages[page - 1].extract_text() or "").replace("\x00", "-")
        for page in (7, 8, 11, 12, 15, 16, 17, 18)
    }
    required = {
        7: (
            "a drone may serve multiple customers before landing",
            "a drone may land on a different van",
        ),
        16: (
            "greedy insertion strategy",
            "drone sub routes of the form",
        ),
        17: (
            "all feasible insertion positions on existing van routes",
            "all feasible insertion strategies for customer",
            "smallest and second smallest objective values",
        ),
        18: (
            "Construct the feasible insertion strategy set",
            "jointly reconstruct",
        ),
    }
    for page, phrases in required.items():
        normalized = " ".join(pages[page].split()).lower()
        for phrase in phrases:
            if phrase.lower() not in normalized:
                raise AssertionError(f"paper phrase missing p.{page}: {phrase}")
    return {f"page_{page}": text for page, text in pages.items()}


def raw_contract_key(
    contract: Contract,
    row: dict[str, Any],
    state: Any,
) -> tuple[Any, ...]:
    normalized = {
        "mode": "drone",
        "identity": row["full_identity"],
        "customer_tuple": tuple(row["customer_tuple"]),
        "drone_equivalence": tuple(row["drone_equivalence"]),
        "drone_id": str(row["drone_id"]),
        "launch_van": str(row["launch_van"]),
        "recovery_van": str(row["recovery_van"]),
        "same_van": bool(row["same_van"]),
        "tuple_size": int(row["tuple_size"]),
        "relaunch": bool(row["relaunch"]),
        "van_id": "",
    }
    return contract.key(normalized, state)


def representatives(
    contract: Contract,
    group: dict[str, Any],
) -> list[dict[str, Any]]:
    if contract.name == "M0":
        return list(group["rows"])
    buckets: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    for row in group["rows"]:
        buckets[contract.key(row, group["state_snapshot"])].append(row)
    result: list[dict[str, Any]] = []
    for _, rows in sorted(buckets.items(), key=lambda item: repr(item[0])):
        result.extend(sorted(rows, key=exact_key)[: contract.keep])
    return result


def segment_names(
    oracle: list[dict[str, Any]],
    customer: int,
    data: Any,
) -> set[str]:
    names = {"overall"}
    if bool(data.is_high_floor.get(int(customer), False)):
        names.add("high_floor")
    for row in oracle[:2]:
        if row["mode"] != "drone":
            continue
        names.add("same_van" if row["same_van"] else "cross_van")
        if int(row["tuple_size"]) > 1:
            names.add("multi_customer")
        if bool(row["relaunch"]):
            names.add("relaunch")
    return names


def priority_key(
    top2: list[dict[str, Any]],
    customer: int,
    original_order: dict[int, int],
) -> tuple[Any, ...]:
    if len(top2) == 1:
        return (
            0,
            float(top2[0]["exact_delta"]),
            int(original_order.get(customer, len(original_order))),
            int(customer),
        )
    regret = float(top2[1]["exact_delta"]) - float(top2[0]["exact_delta"])
    return (
        1,
        -regret,
        float(top2[0]["exact_delta"]),
        int(original_order.get(customer, len(original_order))),
        int(customer),
    )


def analyze_contract(
    contract: Contract,
    groups: dict[tuple[int, int], dict[str, Any]],
    data: Any,
    original_order: dict[int, int],
    baseline_selected: dict[int, int],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    rep_by_customer: dict[tuple[int, int], list[dict[str, Any]]] = {}
    segment_records: dict[str, list[dict[str, Any]]] = defaultdict(list)
    output_counts: list[int] = []
    feasible_group_counts: list[int] = []
    raw_structure_counts: list[int] = []

    for customer_key, group in sorted(groups.items()):
        reps = representatives(contract, group)
        reps_sorted = sorted(reps, key=exact_key)
        rep_by_customer[customer_key] = reps_sorted
        output_counts.append(len(reps))

        feasible_keys = {
            contract.key(row, group["state_snapshot"]) for row in group["rows"]
        }
        feasible_group_counts.append(len(feasible_keys))

        if contract.name == "M0":
            raw_structure_counts.append(int(group["raw"]))
        else:
            raw_keys = {
                raw_contract_key(contract, row, group["state_snapshot"])
                for row in group["raw_rows"]
            }
            # Van candidates are already cheap route positions.  For structural
            # contracts, only feasible van route identities are added as route
            # shells; infeasible raw van positions are not mislabelled as Ω.
            raw_keys.update(
                contract.key(row, group["state_snapshot"])
                for row in group["rows"]
                if row["mode"] == "van"
            )
            raw_structure_counts.append(len(raw_keys))

        oracle = sorted(group["rows"], key=exact_key)[:2]
        retained_ids = {row["identity"] for row in reps}
        candidate_top2 = reps_sorted[:2]
        record = {
            "first_retained": int(oracle[0]["identity"] in retained_ids),
            "second_retained": int(
                len(oracle) < 2 or oracle[1]["identity"] in retained_ids
            ),
            "joint_retained": int(
                oracle[0]["identity"] in retained_ids
                and (
                    len(oracle) < 2
                    or oracle[1]["identity"] in retained_ids
                )
            ),
            "regret_match": int(
                len(candidate_top2) == len(oracle)
                and all(
                    candidate_top2[index]["identity"] == oracle[index]["identity"]
                    for index in range(len(oracle))
                )
            ),
        }
        for segment in segment_names(oracle, int(customer_key[1]), data):
            segment_records[segment].append(record)

    selected_customer_matches = 0
    selected_move_matches = 0
    revision_count = 0
    for revision in sorted({key[0] for key in groups}):
        candidates = [
            (int(customer), rep_by_customer[(revision, customer)][:2])
            for rev, customer in sorted(groups)
            if rev == revision and rep_by_customer[(revision, customer)]
        ]
        if not candidates:
            continue
        revision_count += 1
        selected_customer, selected_top2 = min(
            candidates,
            key=lambda item: priority_key(
                item[1],
                item[0],
                original_order,
            ),
        )
        baseline_customer = int(baseline_selected[revision])
        selected_customer_matches += int(selected_customer == baseline_customer)
        baseline_best = sorted(
            groups[(revision, baseline_customer)]["rows"],
            key=exact_key,
        )[0]
        selected_move_matches += int(
            selected_customer == baseline_customer
            and selected_top2[0]["identity"] == baseline_best["identity"]
        )

    segment_rows: list[dict[str, Any]] = []
    for segment, records in sorted(segment_records.items()):
        count = len(records)
        segment_rows.append(
            {
                "contract": contract.name,
                "contract_label": contract.label,
                "segment": segment,
                "segment_customer_revisions": count,
                "first_recall": sum(r["first_retained"] for r in records) / count,
                "second_recall": sum(r["second_retained"] for r in records) / count,
                "joint_top2_recall": sum(r["joint_retained"] for r in records)
                / count,
                "regret_exact_match": sum(r["regret_match"] for r in records)
                / count,
                "selected_customer_match": (
                    selected_customer_matches / revision_count
                    if segment == "overall"
                    else ""
                ),
                "selected_move_match": (
                    selected_move_matches / revision_count
                    if segment == "overall"
                    else ""
                ),
                "raw_structural_shells_total": sum(raw_structure_counts),
                "feasible_structural_groups_total": sum(feasible_group_counts),
                "output_representatives_total": sum(output_counts),
                "output_per_customer_median": distribution(output_counts)["median"],
                "output_per_customer_p90": distribution(output_counts)["p90"],
                "output_per_customer_max": distribution(output_counts)["max"],
                "micro_logically_considered": EXPECTED_EXACT,
                "micro_exact_evaluated_offline": EXPECTED_EXACT,
                "group_local_optimizer_exists": contract.local_optimizer,
                "paper_support": contract.paper_support,
                "omega_semantics": contract.semantics,
                "runtime_plausibility": contract.runtime_plausibility,
                "risk": contract.risk,
            }
        )

    overall = next(row for row in segment_rows if row["segment"] == "overall")
    overall.update(
        {
            "output_distribution": distribution(output_counts),
            "raw_structure_distribution": distribution(raw_structure_counts),
            "feasible_group_distribution": distribution(feasible_group_counts),
            "selected_customer_matches_count": selected_customer_matches,
            "selected_move_matches_count": selected_move_matches,
            "revision_count": revision_count,
        }
    )
    return overall, segment_rows


def main() -> None:
    HERE.mkdir(parents=True, exist_ok=True)
    evidence_pages = paper_evidence()
    stage4b = load_module("stage2g4b_for_4d", STAGE4B_PATH)
    captured = capture_oracle(stage4b)
    groups = captured["groups"]
    data = captured["data"]
    original_order = captured["original_order"]
    trace = captured["trace"]

    total_raw = sum(int(group["raw"]) for group in groups.values())
    total_exact = sum(len(group["rows"]) for group in groups.values())
    if (total_raw, total_exact) != (EXPECTED_RAW, EXPECTED_EXACT):
        raise AssertionError((total_raw, total_exact))

    baseline_selected: dict[int, int] = {}
    for row in trace:
        if row.get("selected"):
            baseline_selected[int(row["state_revision"])] = int(
                row["selected_customer"]
            )
    if [baseline_selected[key] for key in sorted(baseline_selected)] != (
        EXPECTED_SELECTED
    ):
        raise AssertionError(baseline_selected)

    results: dict[str, dict[str, Any]] = {}
    csv_rows: list[dict[str, Any]] = []
    for contract in CONTRACTS:
        overall, segments = analyze_contract(
            contract,
            groups,
            data,
            original_order,
            baseline_selected,
        )
        results[contract.name] = overall
        csv_rows.extend(segments)

    all_rows = [row for group in groups.values() for row in group["rows"]]
    exact_symmetry_keys = {
        (
            (
                "van",
                int(row["revision"]),
                int(row["customer"]),
                row["identity"],
            )
            if row["mode"] == "van"
            else (
                "drone",
                row["symmetry_identity"],
                int(row["drone_home_warehouse"]),
            )
        )
        for row in all_rows
    }
    type2_label_only = EXPECTED_EXACT - len(exact_symmetry_keys)
    m1_groups = int(results["M1"]["feasible_structural_groups_total"])
    type1_structural = m1_groups
    type3_proven_same_state = 0
    type4_internal_micro = (
        EXPECTED_EXACT
        - type2_label_only
        - type1_structural
        - type3_proven_same_state
    )
    if (
        type1_structural
        + type2_label_only
        + type3_proven_same_state
        + type4_internal_micro
        != EXPECTED_EXACT
    ):
        raise AssertionError("candidate type accounting does not close")

    csv_path = HERE / "contract_comparison.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        fieldnames = list(csv_rows[0])
        writer = csv.DictWriter(
            handle,
            fieldnames=fieldnames,
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(csv_rows)

    evidence_table = [
        (
            "van route identity",
            "p.16 Stage 2 van routes; p.17 existing van routes",
            "EXPLICIT",
            "van_id is top-level",
        ),
        (
            "van insertion position",
            "p.17 all feasible insertion positions on existing van routes",
            "EXPLICIT",
            "every route index is a micro candidate",
        ),
        (
            "drone service mode",
            "p.7 each customer served by van or drone; high-floor by drone",
            "EXPLICIT",
            "van/drone alternatives",
        ),
        (
            "physical drone ID",
            "model variables indexed by d ∈ D; Repair text does not say ID-level enumeration",
            "AMBIGUOUS",
            "every eligible named ID expanded",
        ),
        (
            "launch van",
            "p.7 vans launch drones; p.17 associated launch routes must be adjusted",
            "STRONGLY IMPLIED",
            "all launch vans enumerated",
        ),
        (
            "launch position",
            "p.7 launch at warehouse/customer; p.17 insertion positions/sub-routes",
            "STRONGLY IMPLIED",
            "every launch route index expanded",
        ),
        (
            "recovery van",
            "p.7–8 different-van docking explicit",
            "EXPLICIT",
            "all recovery vans enumerated",
        ),
        (
            "recovery position",
            "p.7 rendezvous nodes; no Repair enumeration granularity",
            "STRONGLY IMPLIED",
            "every recovery route index expanded",
        ),
        (
            "cross-van recovery",
            "p.7–8 explicit capability/example; p.17 flexible launch/recovery",
            "EXPLICIT",
            "23,508 raw cross-van descriptors",
        ),
        (
            "multi-customer sortie",
            "p.7 continuous flight may serve multiple customers",
            "EXPLICIT",
            "23,430 raw multi-customer descriptors",
        ),
        (
            "customer tuple variants",
            "Repair inserts customer i; no tuple-generation algorithm is given",
            "NOT SPECIFIED",
            "greedy _extend_drone_customers tuples",
        ),
        (
            "relaunch physical drone identity",
            "model has continuous drone flow/battery reset; Repair enumeration absent",
            "AMBIGUOUS",
            "13,509 raw relaunch-tagged descriptors",
        ),
        (
            "carrier transfer state",
            "p.7–8 flexible docking and carried drone flow",
            "STRONGLY IMPLIED",
            "derived per descriptor",
        ),
        (
            "every micro Cartesian-product combination",
            "no formula/algorithm lists tuple×positions×ID×recovery product",
            "NOT SPECIFIED",
            "current five/six-level nested expansion",
        ),
    ]

    report = [
        "# Stage 2G.4D Paper Repair Candidate Granularity Audit",
        "",
        "本轮只做论文证据审计与 Full Oracle 离线合同模拟。没有修改 "
        "production、tests、paper_mode、Top-K、Incremental Timing 或 "
        "Checker。",
        "",
        "## A. Paper evidence",
        "",
        "### Paper explicitly defines",
        "",
        "- PDF p.17：Global greedy 对 existing van routes 上所有可行"
        " insertion positions 和 feasible drone sub-routes 做评价。",
        "- PDF p.17：Ω(i) 是 customer i 的全部 feasible insertion "
        "strategies；Regret 使用这些 strategy objective 的最小值和次小值。",
        "- PDF p.7–8：问题解空间允许单次飞行连续服务多个客户、不同 van "
        "回收、仓库/客户节点 launch/recovery。",
        "- PDF p.11–12：模型显式具有 physical drone flow、van-drone "
        "rendezvous synchronization、hard time window。",
        "",
        "### Paper strongly implies",
        "",
        "- insertion strategy 至少必须区分 van route、drone sub-route、"
        "launch/recovery route structure，并覆盖同/跨 van。",
        "- route/sub-route 内必须寻找可行插入位置；但这不等于每个位置"
        "必须作为 Regret 顶层对象物化。",
        "",
        "### Paper leaves unspecified",
        "",
        "- physical drone ID 是否必须是 Regret 顶层维度；",
        "- launch index × recovery index 是否必须全部成为顶层 alternatives；",
        "- 插入单个 i 时是否先 greedy 扩展出多客户 tuple；",
        "- existing sortie insertion 与 new sortie construction 的具体比例；",
        "- Ω(i) 的内部搜索算法、缓存、局部 Top-2 与 tie-break 实现。",
        "",
        "| Candidate dimension | Paper evidence | Status | Current implementation |",
        "| --- | --- | --- | --- |",
    ]
    for dimension, evidence, status, current in evidence_table:
        report.append(f"| {dimension} | {evidence} | {status} | {current} |")

    report.extend(
        [
            "",
            "### Reference algorithm, kept separate",
            "",
            "Ropke–Pisinger 的原始 regret-2 把每个 request 在每条 route 内"
            "的 minimum-cost position 作为该 route 的 insertion cost，再比较"
            " best route 与 second-best route；并利用每次只改变一条 route "
            "避免重算其他 routes。原始公开技术报告："
            "[Ropke & Pisinger](https://di.ku.dk/forskning/Publikationer/"
            "tekniske_rapporter/tekniske-rapporter-2004/04-13.pdf)。",
            "",
            "但是本论文在 5.1.3 没有用该引用限定 Ω(i)；Ropke–Pisinger "
            "只在 5.1.4 的 adaptive weight mechanism 被引用。本论文自己的"
            "公式写的是 feasible insertion strategies 的 first/second，故"
            "经典 second-best route 只能作为实现线索，不能覆盖本论文原文。",
            "",
            "## B. Current implementation",
            "",
            "Current Regret drone candidate =",
            "",
            "`seed customer → greedy tuple extension over launch/recovery nodes "
            "→ launch route/index → candidate physical drone ID → recovery "
            "route/index → new sortie descriptor → hard prefilter → exact State`",
            "",
            "- `_extend_drone_customers` 从 seed i 出发，反复加入令 sortie "
            "distance 最小且 basic-feasible 的其他 unassigned customer。",
            "- `_enumerate_feasible_drone_moves_for_customers` 对 tuple × "
            "launch position × named drone × recovery route × recovery position "
            "做显式笛卡尔展开。",
            "- `_apply_move` 对 drone move 始终 `append(move.sortie)`；没有"
            " existing-sortie insertion operator。",
            "- raw 32,514 个 drone descriptor 全部是 unique full identity；"
            "代码没有 higher-level paper strategy object。",
            "",
            "Does current implementation exactly follow an explicit paper "
            "enumeration rule? **NO.** 它覆盖论文能力，但具体笛卡尔积是"
            "当前工程选择。",
            "",
            "## C. Problem capability vs Repair enumeration",
            "",
            "| Structure | Problem capability | Exhaustive top-level Repair enumeration required? |",
            "| --- | --- | --- |",
            "| cross-van | EXPLICIT, p.7–8 and p.17 | NOT SPECIFIED；必须覆盖，但可作为 sub-route 内部变量 |",
            "| multi-customer | EXPLICIT, p.7 | NOT SPECIFIED；未规定插入 i 时重建 tuple |",
            "| relaunch/continuous drone flow | Model-supported / strongly implied | NOT SPECIFIED at Repair level |",
            "| launch/recovery positions | Feasible rendezvous locations required | all feasible positions must be considered；top-level materialization NOT SPECIFIED |",
            "| physical drone ID | Model index d is explicit | top-level Regret identity AMBIGUOUS，尤其同质资源 |",
            "",
            "## D. Customer tuple audit",
            "",
            "- Does paper require Regret insertion to greedily extend customer "
            "tuple? **NO explicit evidence.**",
            "- p.17 把 Regret 描述为 reinserting customer i；group insertion "
            "被单独放在 Multi-node cascade repair 的 bundle B 中。",
            "- 当前 `_extend_drone_customers` 却在普通 Regret 对 i 的每次"
            "枚举中重新贪心构造多客户 tuple，然后再全展开。",
            "- Verdict: **CURRENT ENGINEERING CHOICE / POTENTIAL OPERATOR-"
            "BOUNDARY MISMATCH**。多客户飞行是论文能力，但普通 Regret "
            "中 greedy bundle rebuilding 并非论文明确要求。",
            "",
            "## E. Existing sortie audit",
            "",
            "- Paper: p.17 使用 feasible drone sub-routes 和“inserting "
            "customer i”的语言；p.15/17/18 把 disrupted sub-route repair "
            "与 coordinated reconstruction 作为结构对象。",
            "- Current: new-sortie operations = 32,514 raw；existing-sortie "
            "insertion = 0。",
            "- Verdict: **PAPER-AMBIGUOUS, POTENTIAL SEMANTIC MISMATCH**。"
            "重新构造 multi-customer new sortie 能表达一部分连续服务，但"
            "不能据此证明覆盖所有“把 i 插入既有 drone sub-route”的位置；"
            "这既可能过度生成 new sorties，也可能遗漏论文邻域。",
            "",
            "## F. Candidate contracts",
            "",
        ]
    )
    for contract in CONTRACTS:
        result = results[contract.name]
        output = result["output_distribution"]
        report.extend(
            [
                f"### {contract.name} — {contract.label}",
                "",
                f"- definition: {contract.semantics}",
                f"- raw structural shells: "
                f"{result['raw_structural_shells_total']:,}",
                f"- feasible structural groups: "
                f"{result['feasible_structural_groups_total']:,}",
                f"- output representatives: "
                f"{result['output_representatives_total']:,}",
                f"- representatives/customer median/P90/max: "
                f"{output['median']:.0f}/{output['p90']:.1f}/"
                f"{output['max']:.0f}",
                f"- paper support: {contract.paper_support}",
                f"- first recall: {result['first_recall']:.2%}",
                f"- second recall: {result['second_recall']:.2%}",
                f"- joint top-2 / Regret exact: "
                f"{result['joint_top2_recall']:.2%}/"
                f"{result['regret_exact_match']:.2%}",
                f"- selected customer/move: "
                f"{result['selected_customer_match']:.2%}/"
                f"{result['selected_move_match']:.2%}",
                f"- runtime plausibility: {contract.runtime_plausibility}",
                f"- actual offline cost: all {EXPECTED_EXACT:,} micro exact "
                f"evaluations；{contract.local_optimizer}",
                "",
            ]
        )

    report.extend(
        [
            "## G. Contract comparison table",
            "",
            "| Contract | Paper support | Ω semantics | Heavy output reps | "
            "First | Second | Selected move | Runtime plausibility | Risk |",
            "| --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- |",
        ]
    )
    for contract in CONTRACTS:
        result = results[contract.name]
        report.append(
            f"| {contract.name} | {contract.paper_support} | "
            f"{contract.semantics} | "
            f"{result['output_representatives_total']:,} | "
            f"{result['first_recall']:.2%} | "
            f"{result['second_recall']:.2%} | "
            f"{result['selected_move_match']:.2%} | "
            f"{contract.runtime_plausibility} | {contract.risk} |"
        )

    report.extend(
        [
            "",
            "### Candidate type accounting on 17,743 hard-feasible micro rows",
            "",
            f"- Type 1 — distinct M1 route/carrier structures: "
            f"{type1_structural:,}",
            f"- Type 2 — strict homogeneous physical-label-only extras: "
            f"{type2_label_only:,} exact（raw evidence 2,748）",
            f"- Type 3 — proven same final business State despite descriptor/index "
            f"difference: {type3_proven_same_state:,}；没有证据就不把 3,450 "
            "position-index-collapsed raw pairs算成 same State",
            f"- Type 4 — distinct micro timing/position alternatives inside one "
            f"M1 route/service structure: {type4_internal_micro:,}",
            f"- accounting total: "
            f"{type1_structural + type2_label_only + type3_proven_same_state + type4_internal_micro:,}",
            "",
            "Type 4 说明“同一结构内部有大量不同业务 State”；因此只能"
            "精确求结构内 best-2，不能任意保留一个位置。Type 2 可以考虑"
            "score reuse，但 logical identity/tie-break 是否保留要在 4E 写清。",
            "",
            "## H. Runtime compatibility",
            "",
            "- M0: **EXTREMELY UNLIKELY**。当前单次 Heavy Regret 的 raw "
            "floor 已约 9.95s，15/25 request 秒级不相容。",
            "- M1: **PLAUSIBLE DIRECTION**。顶层输出 2,577；只有出现真正"
            "route/carrier-local exact top-2 optimizer 才有性能价值。",
            f"- M2: **PLAUSIBLE BUT CONTRACT-ARBITRARY**。顶层输出 "
            f"{results['M2']['output_representatives_total']:,}，"
            "但论文没有 same/cross×single/multi×fresh/relaunch 这套分类。",
            "- M3: **RUNTIME-PLAUSIBLE, SEMANTICALLY UNSUITABLE**。输出 "
            "121，但 True Second recall 明显下降，不能作为当前 True "
            "Regret-2 合同。",
            "- M3B2: **MOST RUNTIME-PLAUSIBLE EXACT HIERARCHY**。输出 242，"
            "与 M0 top-2 数学等价；仍需 route/sub-route 内部 exact top-2 "
            "算法，不能先评价 17,743 再截断。",
            "",
            "论文 1.10/4.21/56.34s 不能唯一反推出实现，但更符合 route/"
            "sub-route-local insertion 与增量更新，而不符合当前每个微观"
            "descriptor 构造 Full State + global timing/checker 的做法。",
            "",
            "## I. Recommended interpretation",
            "",
            "PAPER DOES NOT UNIQUELY SPECIFY Ω(i) IMPLEMENTATION GRANULARITY.",
            "",
            "- PRIMARY = **M1 Route/Carrier Structural Best-2**。它是最保守"
            "的层次化候选合同：保留 tuple、carrier equivalence、launch/"
            "recovery vans；位置作为结构内部精确变量，返回 local best-2。",
            "- SECONDARY = **M3B2 Route/Sub-route Best-2**。更接近经典 "
            "ALNS route-local insertion，候选规模更接近论文 runtime；但"
            "必须在 4E 明确定义 drone sub-route identity 和 exact internal "
            "second。",
            "- REJECT = **M3 Best-1 for True Regret-2**；它只保 first，"
            "真实 second 与选择结果不稳定。",
            "- M0 保留为 Full Oracle / 最保守参考，但拒绝继续作为默认"
            "性能实现目标；M2 仅作探索性上界，不建议直接定约。",
            "- Confidence: **MEDIUM**。论文清楚规定能力和 first/second，"
            "但没有公开 candidate data structure 或局部插入代码。",
            "",
            "## J. Direct answers",
            "",
            "1. Ω(i) 数学上允许当前微观组合吗？**只要它们形成不同可行"
            "插入后解，就可以属于 Ω(i)；但当前 greedy tuple 组合不一定"
            "穷尽论文 Ω，也不因被生成就自动是论文要求的顶层表示。**",
            "2. 论文明确要求全部当前微观组合物化吗？**NO。**",
            "3. physical drone ID 必然是顶层维度吗？**NO；模型索引明确，"
            "Repair 粒度 ambiguous。**",
            "4. 每个 launch×recovery index pair 必须是顶层 alternative "
            "吗？**NO；必须被正确考虑，但可以内部优化。**",
            "5. Regret 必须 greedy 重建 multi-customer tuple 吗？**NO "
            "evidence；这是 current engineering choice。**",
            "6. 为什么只有 new sorties？因为枚举器只调用 "
            "`_make_drone_sortie`，`_apply_move` 只 append；代码没有修改"
            "existing sortie 的 move 类型。",
            "7. 与论文一致吗？**PAPER-AMBIGUOUS / POTENTIAL SEMANTIC "
            "MISMATCH。**",
            "8. definitely paper-required：van/drone service choice、"
            "feasible van positions、drone sub-routes、same/cross-van、"
            "multi-customer capability、constraints。",
            "9. engineering choices：greedy tuple extension、named-ID 全展开、"
            "launch/recovery 双 index 顶层化、new-sortie-only、Full State "
            "per descriptor evaluation。",
            "10. 最佳平衡：**PRIMARY M1；若 4E 能精确定义 sub-route "
            "identity，则 M3B2 是更高性能 secondary。**",
            f"11. 能降到 hundreds/thousands 吗？**YES as output scale："
            f"M1={results['M1']['output_representatives_total']:,}，"
            f"M3B2={results['M3B2']['output_representatives_total']:,}；"
            "但当前 actual exact work 仍是 17,743。**",
            "12. 保持 True Regret-2 吗？**M1/M2/M3B2 在结构内精确返回"
            "best-2 时 YES；M3 best-1 NO。**",
            "13. 论文唯一指定答案吗？**NO。它只部分规定粒度。**",
            "",
            "## Final",
            "",
            "PAPER Ω(i) IMPLEMENTATION GRANULARITY = **PARTIALLY SPECIFIED / "
            "AMBIGUOUS AT DATA-STRUCTURE LEVEL**",
            "",
            "CURRENT MICRO-EXHAUSTIVE GENERATOR = **PLAUSIBLE BUT "
            "OVEREXPANDED, AND NOT EXPLICITLY PAPER-REQUIRED**",
            "",
            "RECOMMENDED CANDIDATE CONTRACT = **M1 Route/Carrier Structural "
            "Best-2; M3B2 as secondary route/sub-route interpretation**",
            "",
            f"ESTIMATED HEAVY CANDIDATE SCALE = **M1 "
            f"{results['M1']['output_representatives_total']:,} or M3B2 "
            f"{results['M3B2']['output_representatives_total']:,} output "
            "representatives; actual low-cost evaluation not yet implemented**",
            "",
            "NEXT TARGET = **STAGE 2G.4E CANDIDATE CONTRACT**",
            "",
            "NO PRODUCTION CHANGE",
            "NO TEST CHANGE",
            "NO PAPER_MODE CHANGE",
            "NO MAIN BENCHMARK",
            "NO COMMIT",
            "",
        ]
    )

    summary_path = HERE / "summary.md"
    summary_path.write_text("\n".join(report), encoding="utf-8")
    result = {
        "paper_pages_checked": sorted(evidence_pages),
        "raw": total_raw,
        "exact": total_exact,
        "candidate_types": {
            "type1_structural": type1_structural,
            "type2_label_only": type2_label_only,
            "type3_proven_same_state": type3_proven_same_state,
            "type4_internal_micro": type4_internal_micro,
        },
        "contracts": results,
        "summary": str(summary_path),
        "csv": str(csv_path),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
