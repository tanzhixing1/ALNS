from copy import deepcopy
import pytest
from rl_alns.state import PDPTWState
from rl_alns.operators import build_initial_solution


def test_repeatable_evaluation_and_input_unchanged(demo):
    raw = deepcopy(demo.raw)
    state = build_initial_solution(demo)
    first = state.evaluate()
    routes = deepcopy(state.routes)
    for _ in range(5):
        assert state.evaluate() == first
        assert state.routes == routes
    assert first.feasible and first.penalty == 0
    assert demo.raw == raw


def test_duplicate_and_missing_order_detection(demo):
    state = build_initial_solution(demo)
    truck = state.new_vehicle("truck", hub=3)
    truck["path"] = [3, 4, 3]
    e = state.evaluate()
    assert ["delivery", "D_1", 2] in e.violations["duplicate_orders"]
    state.remove_customers([9])
    assert ["pickup", "P_2"] in state.evaluate().violations["missing_orders"]


def test_floor_rule_cannot_be_bypassed(demo):
    state = PDPTWState(demo)
    state.new_vehicle("truck")["path"] = [3, 6, 3]
    assert ["delivery", "D_3", 0] in state.evaluate().violations["floor"]


def test_multiple_orders_at_same_node(make_instance):
    def change(raw):
        raw["containers"] = {}
        raw["orders"] = {"delivery": {"A": {"destination": 4, "weight": 1, "service_time": 3, "time_window": [0, 100]},
                                       "B": {"destination": 4, "weight": 2, "service_time": 2, "time_window": [0, 2]}}, "pickup": {}}
    data = make_instance(change)
    state = PDPTWState(data)
    truck = state.new_vehicle("truck")
    truck["path"] = [3, 4, 3]
    e = state.evaluate()
    assert "missing_orders" not in e.violations
    assert "timewindow" in e.violations
    assert truck["load"] == 3
    assert truck["departure_times"][1]-truck["arrival_times"][1] == pytest.approx(5)


def test_truck_carries_drone_deliveries(make_instance):
    data = make_instance(lambda raw: raw["parameters"]["Truck"].update(load_capacity=3))
    state = PDPTWState(data)
    truck = state.new_vehicle("truck")
    drone = state.new_vehicle("drone", carrier=truck["id"], launch_node=3, recover_node=3)
    drone["path"] = [3, 6, 3]
    e = state.evaluate()
    assert truck["load"] == 5
    assert any(v[0] == "truck" for v in e.violations["capacity"])
    assert drone["recover_time"] >= drone["launch_time"]


def test_drone_delay_propagates_and_later_launch_uses_updated_time(make_instance):
    def change(raw):
        raw["containers"] = {}
        raw["parameters"]["Drone"]["speed"] = 0.01
        raw["orders"]["delivery"]["D_2"]["time_window"] = [0, 10]
    data = make_instance(change)
    state = PDPTWState(data)
    truck = state.new_vehicle("truck")
    truck["path"] = [3, 4, 5, 3]
    first = state.new_vehicle("drone", carrier=0, launch_node=3, recover_node=4)
    first["path"] = [3, 6, 4]
    second = state.new_vehicle("drone", carrier=0, launch_node=4, recover_node=3)
    second["path"] = [4, 8, 3]
    e = state.evaluate()
    assert first["recover_time"] <= second["launch_time"]
    assert second["launch_time"] == truck["departure_times"][1]
    assert truck["waiting_time"] > 0
    assert any(v[3] == "D_2" for v in e.violations["timewindow"])
    assert state.evaluate() == e


def test_missing_anchor_and_missing_carrier(demo):
    state = PDPTWState(demo)
    state.new_vehicle("truck")
    drone = state.new_vehicle("drone", carrier=0, launch_node=4, recover_node=3)
    drone["path"] = [4, 6, 3]
    assert "drone" in state.evaluate().violations
    drone["carrier"] = 99
    assert [drone["id"], "not_launched"] in state.evaluate().violations["drone"]


def test_container_precedes_truck_departure(demo):
    state = build_initial_solution(demo)
    tractor = next(r for r in state.routes if r["type"] == "tractor")
    trucks = [r for r in state.routes if r["type"] == "truck"]
    # At least one carrier transports goods from CT_1.
    assert any(t["start_time"] == tractor["departure_times"][3] for t in trucks)


def test_load_energy_and_range_are_checked(make_instance):
    def change(raw):
        raw["containers"] = {}
        raw["parameters"]["Drone"].update(load_capacity=1, battery_capacity=0.001, maximum_driving_distance=0.01)
    data = make_instance(change)
    state = PDPTWState(data)
    state.new_vehicle("truck")
    drone = state.new_vehicle("drone", carrier=0, launch_node=3, recover_node=3)
    drone["path"] = [3, 6, 3]
    e = state.evaluate()
    dist_out, dist_back = data.distance("drone", 3, 6), data.distance("drone", 6, 3)
    assert drone["energy"] == pytest.approx((0.217*5+0.185)*dist_out+0.185*dist_back)
    assert {"drone", "capacity", "distance"} <= e.violations.keys()
