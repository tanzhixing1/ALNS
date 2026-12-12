import unittest
from random import Random
from bench_v23 import CASES
from combined import op,PDPTWInstance,PDPTWState
from layer_v23 import bounded,counts,audit


class QuotaTests(unittest.TestCase):
    def setUp(self):
        self.d=PDPTWInstance(CASES['50_1'])
        self.s=PDPTWState(self.d)
        for _ in range(3):
            self.s.new_vehicle('truck',hub=3)

    def test_guards(self):
        with bounded(3):
            with self.assertRaises(ValueError):
                self.s.new_vehicle('truck',hub=3)
            self.s.new_vehicle('truck',hub=4)
            self.assertEqual(counts(self.s.routes),{3:3,4:1})
            for n in (11,6):
                opts=op.insertion_options(self.s,n)
                self.assertTrue(opts)
                self.assertFalse(any(a.kind in ('new_truck','new_carrier') for _,a in opts))
            self.assertTrue(any(a.kind=='new_carrier' for _,a in op.insertion_options(self.s,18)))

    def test_restoration_and_final(self):
        self.s.new_vehicle('truck',hub=3)
        before=self.s.evaluate()
        with bounded(3):
            e=self.s.evaluate()
            self.assertTrue('hub_fleet' in e.violations and not e.feasible)
            self.assertGreater(e.penalty,before.penalty)
        self.assertNotIn('hub_fleet',self.s.evaluate().violations)

    def test_repair_types(self):
        with bounded(3):
            start=op.build_initial_solution(self.d)
            self.assertEqual(counts(start.routes),{3:3,4:1})
            self.assertTrue(start.evaluate().feasible)
            for idx in range(4):
                st=start.clone()
                removed=st.remove_customers([6,24])
                op.repair(st,removed,idx,Random(7))
                self.assertFalse(audit(st.routes,3))
                self.assertEqual(st.served_nodes(),set(self.d.customers))


if __name__=='__main__':
    unittest.main()
