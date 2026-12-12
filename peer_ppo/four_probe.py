"""Isolated native repair microbenchmarks. No changes to source packages."""
import contextlib, io, json, random, statistics, sys, time
from pathlib import Path
from run import PEER

versions=['main','real','copy','clean']
def probe(version):
    source=PEER/'archive/original_code'/dict(main='',real='真实数据',copy='真实数据 - 副本',clean='')[version]
    clean=version=='clean'
    if clean:
        from rl_alns.problem import PDPTWInstance
        from rl_alns.state import PDPTWState
        from rl_alns import operators as op
    else:
        sys.path.insert(0,str(source))
        from problem_def import PDPTWInstance
        from pdptw_state import PDPTWState
        import alns_operators as op
    data=PDPTWInstance(str(PEER/'rl_alns/examples/demo.json'))
    methods=['greedy','insert_drone_first','local_greedy','regret']
    if version=='copy': methods.append('insert_drone_multi')
    old=PDPTWState.objective
    def count(st):
        nonlocal calls
        calls+=1
        return old(st)
    PDPTWState.objective=count
    report={}
    for idx,key in enumerate(methods):
        samples=[]
        for i in range(6):
            st=PDPTWState(data)
            tr=st.new_vehicle('truck')
            tr['path']=[3,4,5,7,3]
            rng=random.Random(7)
            calls=0
            start=time.perf_counter()
            if clean: op.repair(st,[6,8,9],idx,rng)
            else: getattr(op,'repair_'+key)(st,[6,8,9],rng,**({'energy_limit':13.8} if idx==4 else {}))
            samples.append((time.perf_counter()-start)*1000)
        report[key]=[calls,round(statistics.median(samples[1:]),3)]
    PDPTWState.objective=old
    if not clean:
        import alns
        assert Path(alns.__file__).parent==source
        alns.save_operator_weights=lambda *a,**kw: None
    runs=[]
    for seed in (7,14,42):
        data=PDPTWInstance(str(PEER/'rl_alns/examples/demo.json'))
        if clean:
            from run import solve,SearchConfig
            cfg=SearchConfig(max_iter=20,seed=seed,cooling=.9995)
        start=time.perf_counter()
        if clean:
            res=solve(data,'alns',cfg)
            elapsed=time.perf_counter()-start
            feasible=res.best.evaluate().feasible
        else:
            best,cost=alns.run_alns(data,max_iter=20,seed=seed,use_saved_weights=False)
            elapsed=time.perf_counter()-start
            feasible=bool(best.check_feasibility_full()[0])
        routes=(res.best if clean else best).routes
        visits=[n for r in routes if r['type'] in ('truck','drone') for n in r['path'][1:-1] if n in range(4,10)]
        floor_ok=not any(n in (6,8) for r in routes if r['type']=='truck' for n in r['path'])
        runs.append([round(elapsed*1000,3),feasible,sorted(visits)==list(range(4,10)),floor_ok])
    report['native20']=runs
    return report

if __name__=='__main__':
    import subprocess
    if len(sys.argv)>1:
        with contextlib.redirect_stdout(io.StringIO()):
            result=probe(sys.argv[1])
        print(json.dumps(result))
    else:
        result={v:json.loads(subprocess.check_output([sys.executable,'-B',__file__,v])) for v in versions}
        Path(__file__).with_name('four_probe_results.json').write_text(json.dumps(result,indent=2))
        print(json.dumps(result))
