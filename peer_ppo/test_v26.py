"""Differential checks against the original, full mixed-demand V2.5 scorer."""
import unittest
from dataclasses import replace
from unittest.mock import patch

from cases_mixed import INPUT
from combined import PDPTWInstance, PDPTWState, op
from evaluate25 import evaluate
from evaluate26 import Scorer
from layer_v26 import overloaded, run
from layer_v2 import route_key
from layer_v23 import bounded
from layer_v25 import build
from upstream_mixed import assign, assignment


class InsertionTests(unittest.TestCase):
    def setUp(self):
        raw = PDPTWInstance(INPUT / '4.json')
        self.d = assign(raw, assignment(raw))
        self.st = PDPTWState(self.d)
        self.scorer = Scorer()
        self.enterContext(patch.object(PDPTWState, 'evaluate', evaluate))

    def van(self, hub, *customers):
        v = self.st.new_vehicle('truck', hub=hub)
        v['path'] = [hub, *customers, hub]
        return v

    def fly(self, van, start, end, *customers):
        f = self.st.new_vehicle('drone', carrier=van['id'], launch_node=start,
                                recover_node=end)
        f['path'] = [start, *customers, end]
        return f

    def signature(self):
        return (route_key(self.st), self.st._next_id.copy(),
                [list(v['carried_drones']) for v in self.st.routes if v['type'] == 'truck'])

    def compare(self, action):
        # Full scoring leaves transient timing fields: run it on a separate clone.
        expected = op._candidate_cost(self.st.clone(), action)
        before = self.signature()
        actual = self.scorer.score(self.st, action)
        self.assertEqual(actual, expected, action)
        self.assertEqual(self.signature(), before)
        return actual

    def check_options(self, node):
        actions = [a for _, a in op.insertion_options(self.st.clone(), node)]
        for a in actions:
            self.compare(a)
        return {a.kind for a in actions}

    def test_cold_start_and_mixed_hubs(self):
        self.assertEqual(self.check_options(6), {'new_carrier', 'new_truck'})
        self.assertEqual(self.check_options(5), {'new_carrier'})
        self.van(3, 9, 22)
        vehicle = self.van(4, 6, 8, 13)
        self.van(55, 12, 28)
        self.fly(vehicle, 4, 13, 17, 39)
        # Pickup only can use all three hubs. Dual demand must follow its box.
        self.assertEqual(self.check_options(16),
                         {'truck', 'drone_existing', 'drone', 'new_carrier', 'new_truck'})
        self.check_options(30)
        self.check_options(51)

    def test_last_missing_customer_and_complete_solution(self):
        # Exercise small cost differences without the large missing-order penalty.
        with bounded(3):
            self.st = build(self.d)
        initial = evaluate(self.st)
        self.assertTrue(initial.feasible)
        anchors = {n for r in self.st.routes if r['type'] == 'drone'
                   for n in (r['launch_node'], r['recover_node'])}
        route, pos = next((r, i) for r in self.st.routes if r['type'] == 'truck'
                          for i, n in enumerate(r['path'][1:-1], 1) if n not in anchors)
        node = route['path'].pop(pos)
        self.assertNotIn(node, self.st.served_nodes())
        self.check_options(node)
        action = op.Insertion('truck', node, route['id'], pos)
        self.assertEqual(self.compare(action), initial.objective)

    def test_same_state_unrelated_path_mutation_and_restore(self):
        other = self.van(3, 9, 22, 33)
        vehicle = self.van(55, 12, 28)
        action = op.Insertion('truck', 46, vehicle['id'], 2)
        first = self.compare(action)
        original = other['path'][:]
        other['path'][1:3] = [22, 9]  # same ID, path object, length and customer set
        self.assertNotEqual(first, self.compare(action))
        other['path'][:] = original
        self.assertEqual(first, self.compare(action))

    def test_reassign_and_restore_on_same_state(self):
        current = assignment(self.d)
        self.van(3, 9)
        self.van(55, 12)
        # Only pickup cargo on this van. The same action remains legal on both views.
        vehicle = self.van(4, 7)
        action = op.Insertion('truck', 16, vehicle['id'], 1)
        first = self.compare(action)
        self.st.data = assign(self.d, {**current, 'CT_2': 3})
        self.assertNotEqual(first, self.compare(action))
        self.st.data = self.d
        self.assertEqual(first, self.compare(action))

    def test_interior_peak_not_visible_at_endpoints(self):
        # Pick up 20 before delivering 20: load 20 -> 40 -> 20 on a 30 kg drone.
        v = self.van(4)
        f = self.fly(v, 4, 4, 18)
        pickup_first = op.Insertion('drone_existing', 7, f['id'], 1)
        pickup_last = op.Insertion('drone_existing', 7, f['id'], 2)
        self.assertGreater(self.compare(pickup_first), self.compare(pickup_last) + 9000)
        self.compare(pickup_first)
        self.assertTrue(overloaded(self.d, [7,18]))
        self.assertFalse(overloaded(self.d, [18,7]))

    def test_guarded_fallback(self):
        self.van(4, 6, 7)
        self.compare(op.Insertion('truck', 6, 0, 1))
        self.assertEqual(self.scorer.stats['fallback'], 1)

    def test_penalty_change(self):
        self.van(4, 6)
        a = op.Insertion('truck', 7, 0, 1)
        old = self.compare(a)
        self.st.penalty_missing *= 2
        self.assertGreater(self.compare(a), old)

    def test_concurrent_flights_multisegment_penalties(self):
        # Set tight limits before the first score to exercise additive penalties.
        self.d.vehicles = dict(self.d.vehicles)
        self.d.vehicles['truck'] = replace(self.d.vehicles['truck'], capacity=45)
        self.d.vehicles['drone'] = replace(self.d.vehicles['drone'], battery=.01, max_distance=2)
        v = self.van(4, 15, 10, 14, 24, 35, 37, 42, 43, 34)
        self.fly(v, 4, 24, 18, 7, 17)
        self.fly(v, 4, 24, 5, 39)
        self.van(3, 33, 22, 41, 44, 9)
        violations = evaluate(self.st.clone()).violations
        self.assertGreater(len(violations['timewindow']), 1)
        self.assertTrue({'capacity', 'distance', 'drone'} <= violations.keys())
        self.check_options(6)
        self.check_options(16)

    def test_recovery_before_another_launch_and_cascade(self):
        v = self.van(4, 6, 8, 10)
        self.fly(v, 4, 8, 17, 39)
        self.fly(v, 8, 4, 18, 5)
        self.check_options(16)
        self.st.remove_customers([8], cascade=True)
        self.check_options(16)
        op.apply_insertion(self.st, op.Insertion('truck', 8, v['id'], 1))
        self.check_options(16)


class Solves(unittest.TestCase):
    def test_scope_and_review_mode(self):
        before = (op._candidate_cost, PDPTWState.evaluate)
        r = run(INPUT/'5.json', seed=7, rounds=3, verify=True)
        self.assertEqual((op._candidate_cost, PDPTWState.evaluate), before)
        self.assertTrue(r['final']['feasible'])
        self.assertEqual(r['variant'], 'V26')

    def test_original_two_hubs(self):
        from cases_mixed import SOURCE
        from layer_v25 import run as original
        src = SOURCE/'4.json'
        x = original(src, 7, rounds=3)
        y = run(src, 7, rounds=3, two_hubs=True)
        for field in ('initial_routes','history','final_routes','final','upstream','destination'):
            self.assertEqual(x[field], y[field])

    def test_early_exit_does_not_promote_another_bundle(self):
        # Run the same cooling schedule on both sides.
        y = run(INPUT/'10.json', 42, rounds=100)
        ref = run(INPUT/'10.json', 42, rounds=100, screen=False)
        self.assertGreater(y['acceleration']['overloaded'], 0)
        self.assertEqual(ref['stats']['trials'] - y['stats']['trials'],
                         y['acceleration']['overloaded'])
        self.assertEqual(y['history'], ref['history'])
        self.assertEqual(y['final_routes'], ref['final_routes'])
        for a, b in zip(y['swaps'], ref['swaps'], strict=True):
            self.assertEqual(a['tests'], b['tests'])

