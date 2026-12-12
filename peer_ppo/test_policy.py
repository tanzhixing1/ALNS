from run import PPO
import numpy as np


def test_update_and_reload(tmp_path):
    p=PPO(7)
    state=(1,2,0,1)
    x=p.features(state)
    prob=p.forward('actor',x)[1][2]
    p.update(state,2,3.,state,True)
    assert p.steps==10 and not p.buffer
    assert p.forward('actor',x)[1][2]>prob
    path=tmp_path/'weights.npz'
    p.save(path)
    other=PPO(9)
    other.load(path)
    for k in p.params:np.testing.assert_array_equal(other.params[k],p.params[k])
