from paper52 import feedback, observation, DIM, PaperPPO
from run import PEER,PDPTWInstance,np
from rl_alns.operators import build_initial_solution
import pytest

@pytest.mark.parametrize('args,expected',[
    ((100,80,90,True),(3,.2,5,1.2)),
    ((100,95,90,True),(1,.05,3,.65)),
    ((100,110,90,True),(1,-.1,1,.1)),
    ((100,110,90,False),(0,-.1,0,-.1))])
def test_feedback(args,expected):
    assert feedback(*args)==pytest.approx(expected)

def test_observation():
    state=build_initial_solution(PDPTWInstance(str(PEER/'data/demo.json')))
    x=observation(state,3,.1,[(0,5),(6,1)])
    assert x.shape==(DIM,) and np.isfinite(x).all()
    assert x[3]==1 and x[-16+6]==1 and x[-32]==1
    assert x[9]==.5 and x[10]==.5
    pi=PaperPPO().forward('actor',x)[1]
    assert pi.sum()==pytest.approx(1)
