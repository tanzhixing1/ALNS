import json
import pytest
from rl_alns.problem import PDPTWInstance


def test_nonconsecutive_ids_and_road_air_separation(tmp_path):
    raw = {"nodes": {"100": [114, 22], "700": [114.01, 22]}, "hub_id": [700],
           "depot_id": [100], "orders": {"delivery": {}, "pickup": {}},
           "parameters": {}, "node_id_order": [700, 100], "distance_matrix": [[0, 5], [4, 0]]}
    path = tmp_path / "matrix.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    data = PDPTWInstance(path)
    assert data.distance("truck", 100, 700) == 4
    assert data.distance("truck", 700, 100) == 5
    assert 0.5 < data.distance("drone", 100, 700) < 2


def test_explicit_metre_and_kmh_conversion(tmp_path):
    raw = {"nodes": {"0": [0, 0], "3": [1000, 0]}, "hub_id": [3], "depot_id": [0],
           "orders": {}, "parameters": {"Truck": {"speed": 60, "maximum_driving_distance": 10000}}}
    path = tmp_path / "units.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    data = PDPTWInstance(path, distance_unit="m", speed_unit="km/h", range_unit="m")
    assert data.distance("truck", 0, 3) == 1
    assert data.vehicles["truck"].speed == 1
    assert data.vehicles["truck"].max_distance == 10


@pytest.mark.parametrize("matrix", [[[0]], [[0, -1], [1, 0]], [[0, float('inf')], [1, 0]]])
def test_malformed_matrix_rejected(tmp_path, matrix):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"nodes": {"0": [0, 0], "3": [1, 0]}, "hub_id": [3], "orders": {},
                    "parameters": {}, "distance_matrix": matrix, "node_id_order": [0, 3]}), encoding="utf-8")
    with pytest.raises(ValueError):
        PDPTWInstance(path)
