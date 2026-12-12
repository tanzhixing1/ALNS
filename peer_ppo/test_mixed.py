import unittest
from copy import deepcopy
from cases_mixed import INPUT, CASES, prepare
from combined import PDPTWInstance, PDPTWState
from upstream_mixed import assign, assignment, schedule
from layer_mixed import moves, run
from audit_v25 import replay
from replay_mixed import audit
from evaluate25 import evaluate


class MixedTests(unittest.TestCase):
    def setUp(self):
        data = PDPTWInstance(INPUT/'4.json')
        self.d = assign(data, assignment(data))

    def test_manifests(self):
        for i in CASES:
            prepare(i)

    def test_targets_and_cache(self):
        d = self.d
        opts = list(moves(PDPTWState(d), set()))
        self.assertEqual(len(opts), 20)
        for _, cid, target, view, nodes in opts:
            self.assertNotEqual(target, assignment(d)[cid])
            for n in nodes:
                self.assertEqual(view.required_hubs(n), {target})
                self.assertEqual(d.required_hubs(n), {assignment(d)[cid]})
        self.assertEqual(len(list(moves(PDPTWState(d), {(opts[0][1],opts[0][2])}))), 19)
        for n in d.customers:
            self.assertEqual(d.weights(n), PDPTWInstance.weights(d, n))
            self.assertEqual(d.required_hubs(n), PDPTWInstance.required_hubs(d, n))

    def test_three_box_reuse(self):
        d = self.d
        jobs = [cid for cid,b in d.containers.items() if b['origin']==2][:3]
        # Isolate the upstream scheduler with just three transport tasks.
        v = deepcopy(d)
        v.containers = {c:dict(d.containers[c], assigned_hub=h) for c,h in zip(jobs,d.hubs)}
        v.up = schedule(v)
        self.assertEqual(len(v.up['duties']), 1)
        self.assertEqual(len(v.up['duties'][0]['tasks']), 3)
        self.assertLess(v.up['total'], schedule(v, reuse=False)['total'])
        replay(v, v.up)

    def test_takeback(self):
        d = self.d
        r = run(INPUT/'4.json', 7, 'B', 1)
        result = audit(d, r['initial_routes'], r['initial'])
        self.assertEqual(sum(result['pickup_by_hub']), 370)
        self.assertGreater(result['pickup_by_drone_kg'], 0)
        self.assertGreater(result['mixed_vans'], 0)
        bad = deepcopy(r['initial_routes'])
        bad[0]['path'][-1] = 999
        with self.assertRaises((AssertionError, ValueError)):
            audit(d, bad, r['initial'])

    def test_pickup_drone_overload(self):
        d = self.d
        st = PDPTWState(d)
        v = st.new_vehicle('truck', hub=3)
        f = st.new_vehicle('drone', carrier=v['id'], launch_node=3, recover_node=3)
        clients = [n for n in d.customers if not d.weights(n)[0]]
        f['path'] = [3, *clients, 3]
        e = evaluate(st)
        self.assertIn('capacity', e.violations)
        self.assertEqual(f['load'], sum(d.weights(n)[1] for n in clients))
        self.assertEqual(v['load'], f['load'])
        self.assertEqual(v['start_time'], 0)

    def test_no_swaps_control(self):
        p = INPUT / '7.json'
        off = run(p, 7, 'V25', 3, interval=0)
        base = run(p, 7, 'B', 3)
        for key in ('initial_routes', 'history', 'final_routes', 'destination'):
            self.assertEqual(off[key], base[key])
