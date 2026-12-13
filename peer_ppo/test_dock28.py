from bench28 import src,read,OUT
from combined import PDPTWInstance,PDPTWState
from upstream_mixed import assign
from dock28 import replay
from online28 import validate

def test_recorded_handoff():
    r=read(OUT/'50_5_42_28.json')
    d=assign(PDPTWInstance(src(50,5)),r['destination'])
    st=PDPTWState(d)
    st.routes=r['final_routes']
    f,w,i,g=r['cross']
    result=validate(d,st.routes,3)
    assert result['manifest']==r['manifest']
    flights={x['flight']:x for x in result['manifest']}
    a=flights[f]['van']
    assert a!=w and flights[f]['unit']==flights[g]['unit']
    assert flights[f]['recover']<=flights[g]['launch']
    assert not replay(st,[f,a,i,g])
    assert not replay(st,[f,w,0,g])
    assert not replay(st,[f,w,i,f])
    assert not replay(st,[f,w,i,9999])
    assert not validate(d,st.routes,1)
    d.max_drones_per_truck=1
    assert not replay(st,[f,w,i,g])
