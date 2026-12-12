import json
from pathlib import Path
import pytest
from rl_alns.problem import PDPTWInstance


@pytest.fixture
def demo():
    return PDPTWInstance(Path(__file__).resolve().parents[1] / "data" / "demo.json")


@pytest.fixture
def make_instance(tmp_path):
    template = json.loads((Path(__file__).resolve().parents[1] / "data" / "demo.json").read_text(encoding="utf-8"))
    def make(change=None):
        raw = json.loads(json.dumps(template))
        if change:
            change(raw)
        path = tmp_path / "instance.json"
        path.write_text(json.dumps(raw), encoding="utf-8")
        return PDPTWInstance(path)
    return make
