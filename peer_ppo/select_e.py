import sys,json,time,random
from pathlib import Path
from unittest.mock import patch
from combined import run,PEER,PDPTWInstance,PDPTWState,op
sys.path.insert(0,str(PEER/'archive/original_code/真实数据'))
from problem_def import PDPTWInstance as Old
from initial_solution import build_initial_solution

root=Path(__file__).resolve().parent
out=root/'selection_e'
out.mkdir(exist_ok=True)
paths={20:root/'heldout52_final/instance_701.json',50:root/'scale52_calibrated/inputs/complex_vrp_data_50_1.json'}
def save(key,obj):
    (out/(key+'.json')).write_text(json.dumps(obj,indent=2,default=str))
    print(key,flush=True)

def initial(n,p):
    d=PDPTWInstance(p)
    old=Old(str(p))
    old.max_drones_per_truck=d.max_drones_per_truck
    for kind,v in d.vehicles.items():
        old.travel_time_matrix_by_type[kind].speed=v.speed
    for name in ('staged','clean'):
        random.seed(7)
        t=time.perf_counter()
        if name=='staged':
            raw=build_initial_solution(old)
            s=PDPTWState(d)
            ids=iter(d.containers)
            trucks={}
            for r in raw.routes:
                if r['type']=='tractor':
                    s.new_vehicle('tractor',container=next(ids))['path']=r['path'][:]
                if r['type']=='truck':
                    tr=s.new_vehicle('truck',hub=r['path'][0])
                    tr['path']=r['path'][:]
                    trucks[r['id']]=tr['id']
            for r in raw.routes:
                if r['type']=='drone':
                    s.new_vehicle('drone',carrier=trucks[r['carrier']],launch_node=r['launch_node'],recover_node=r['recover_node'])['path']=r['path'][:]
        else:
            original=PDPTWState.__init__
            def calibrated(self,data):
                original(self,data)
                if n==50:
                    self.penalty_wait_truck=self.penalty_wait_tractor=5/60
            with patch.object(PDPTWState,'__init__',calibrated):
                s=op.build_initial_solution(d)
        if n==50:
            s.penalty_wait_truck=s.penalty_wait_tractor=5/60
        e=s.evaluate()
        save(f'init_{n}_{name}',dict(seconds=time.perf_counter()-t,e=e.to_dict(),routes=s.routes))

if __name__=='__main__':
    for n,p in paths.items(): initial(n,p)
    modes=['truck','layer','fast']
    for n,p in paths.items():
        for j,seed in enumerate((7,14,42)):
            group=[]
            for mode in modes[j:]+modes[:j]:
                key=f'run_{n}_{seed}_{mode}'
                if (out/(key+'.json')).exists():
                    r=json.loads((out/(key+'.json')).read_text())
                else:
                    r=run(p,20,seed,mode,calibrated=n==50)
                    save(key,r)
                group.append(r)
            assert len({r['initial'] for r in group})==1 and all(r['rounds']==20 for r in group)
