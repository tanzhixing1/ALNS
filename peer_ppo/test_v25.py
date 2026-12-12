import unittest
from copy import deepcopy
from bench_v25 import INPUT,read,path
from audit_v25 import replay,validate
from upstream25 import assign,assignment,schedule
from combined import PDPTWInstance
from layer_v25 import run


class DutyTests(unittest.TestCase):
    def setUp(self):
        self.d=PDPTWInstance(INPUT/'4.json')
        self.orig=assignment(self.d)
        self.view=assign(self.d,{**self.orig,'CT_2':3})

    def test_local(self):
        up=schedule(self.d)
        self.assertEqual(len(up['local']),5)
        self.assertEqual(up['ready']['CT_1'],self.d.containers['CT_1']['service_time'])
        self.assertEqual(len(up['duties']),5)
        replay(self.d,up)

    def test_reuse(self):
        up=self.view.up
        self.assertEqual(len(up['duties']),4)
        self.assertLess(up['total'],schedule(self.view,False)['total'])
        replay(self.view,up)
        self.assertEqual(assignment(self.d),self.orig)
        self.assertEqual(self.view.containers['CT_2']['origin'],2)

    def test_bad_clock(self):
        up=deepcopy(self.view.up)
        duty=next(t for t in up['duties'] if len(t['tasks'])==2)
        duty['tasks'][1]['load_at']=0
        with self.assertRaises(AssertionError):
            replay(self.view,up)

    def test_transfer(self):
        changed=assign(self.view,{**assignment(self.view),'CT_1':3})
        self.assertNotIn('CT_1',changed.up['local'])
        replay(changed,changed.up)
        self.assertIn('CT_1',self.view.up['local'])

    def test_record(self):
        self.assertGreater(validate([4,7,'V25'])['accepted'],0)

    def test_off(self):
        args=INPUT/'4.json',7
        off=run(*args,'V25',3,interval=0)
        fixed=run(*args,'B',3)
        for key in ('initial_routes','history','final','final_routes','destination'):
            self.assertEqual(off[key],fixed[key])
