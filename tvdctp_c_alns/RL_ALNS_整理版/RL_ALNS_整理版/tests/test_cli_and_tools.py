import json
from pathlib import Path
import pytest
from rl_alns.cli import main
from rl_alns.problem import PDPTWInstance
from tools.convert_txt import convert
from tools.generate_instance import generate


def test_solve_exports_trace_and_policy(tmp_path):
    assert main(["solve", "--iterations", "3", "--patience", "0", "--output", str(tmp_path)]) == 0
    results = [p for p in tmp_path.glob("*.json") if p.name != "online_q_policy.json"]
    assert len(results) == 1
    data = json.loads(results[0].read_text(encoding="utf-8"))
    assert data["result"]["iterations"] == 3 and data["result"]["feasible"]
    assert results[0].with_suffix(".csv").exists()
    assert json.loads((tmp_path / "online_q_policy.json").read_text(encoding="utf-8"))["updates"] == 3


def test_cli_training_resume_and_frozen_solve(tmp_path):
    model = tmp_path / "model.json"
    train = ["train", "--episodes", "1", "--iterations", "4", "--patience", "0", "--model", str(model), "--output", str(tmp_path / "train")]
    assert main(train) == 0
    assert main(train+["--resume"]) == 0
    checkpoint = json.loads(model.read_text(encoding="utf-8"))
    assert checkpoint["updates"] == 8 and checkpoint["episodes"] == 2
    before = model.read_bytes()
    assert main(["solve", "--model", str(model), "--iterations", "3", "--output", str(tmp_path / "solve")]) == 0
    assert model.read_bytes() == before
    assert not (tmp_path / "solve" / "online_q_policy.json").exists()


def test_batch_bad_instance_returns_failure_and_continues(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text('{"nodes":{}}', encoding="utf-8")
    demo = Path(__file__).resolve().parents[1] / "data" / "demo.json"
    out = tmp_path / "out"
    assert main(["batch", "--instances", str(bad), str(demo), "--iterations", "2", "--output", str(out)]) == 1
    assert len(json.loads((out / "batch_failures.json").read_text(encoding="utf-8"))) == 1
    assert (out / "batch_summary.csv").exists()


def test_txt_converter_resolves_containers_after_customers():
    raw = convert(["[INFRASTRUCTURE]", "HUB 3 H_1 0 0", "CT_1 20 H_1 hub 3 0 0 C_1 5",
                   "CUS 4 C_1 1 1 2 1 0 100 0", "[Vehicle]", "2 1 2 30 50 100"])
    assert raw["containers"]["CT_1"]["orders"] == ["C_1"]
    assert raw["containers"]["CT_1"]["weight"] == 2
    assert raw["source_vehicle_counts"]["Truck"] == 2
    with pytest.raises(ValueError, match="unsupported section"):
        convert(["[UNKNOWN]"])


def test_generated_instance_reproducible_and_valid(tmp_path):
    a, b = generate(10, 123), generate(10, 123)
    assert a == b
    path = tmp_path / "generated.json"
    path.write_text(json.dumps(a), encoding="utf-8")
    assert len(PDPTWInstance(path).customers) == 10
