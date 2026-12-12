"""Run: python -B peer_ppo/test_layer_v2.py"""
import unittest
from collections import Counter
from random import Random
from types import SimpleNamespace as NS
from unittest.mock import patch
import combined
import layer_v2 as v2


class Tests(unittest.TestCase):
    demo=combined.PEER/'rl_alns/examples/demo.json'

    def test_original_is_unchanged(self):
        before=combined.solve
        original=combined.run(self.demo,20,7,'layer')
        wrapper=v2.run(self.demo,'original',7,20)
        for key in ('initial','final','actions','stats'):
            self.assertEqual(original[key],wrapper[key])
        self.assertIs(before,combined.solve)
        self.assertIs(combined.solve.__globals__['repair'],combined.op.repair)

    def test_gate_and_cooling(self):
        r=v2.run(self.demo,'full',7,20)
        self.assertAlmostEqual(r['config']['cooling']**19,.05)
        self.assertEqual(r['config']['remove_ratio'],.05)
        self.assertTrue(all(not h['bundle'] or h['eligible'] for h in r['history']))
        self.assertTrue(r['final']['feasible'])

    def test_compatible_first_and_fallback(self):
        state=NS(routes=[{'id':i,'type':'truck','path':[hub,hub]} for i,hub in enumerate([1,2,2])],
                 data=NS(required_hubs=lambda n:{2}),served_nodes=lambda:set(),prune_empty_trucks=lambda:None)
        events=Counter()
        calls=[]
        def opts(st,node,local_truck=None):
            calls.append(local_truck)
            return [(1,NS(kind='truck' if local_truck is None else 'new_truck'))]
        with patch.object(v2.op,'insertion_options',opts),patch.object(v2.op,'apply_insertion') as apply:
            v2.local_repair(state,[6],Random(7),events)
            self.assertIn(calls[0],(1,2))
            self.assertIsNone(calls[1])
            self.assertEqual(events['avoided_open'],1)
            self.assertEqual(apply.call_args.args[1].kind,'truck')


if __name__=='__main__':
    unittest.main()
