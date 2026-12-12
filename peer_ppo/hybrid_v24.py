"""Record the extra arm separately; never overwrite the original three arms."""
import json
import sys
import time
from bench_v24 import OUT, HERE, INPUT, ROUNDS, save, digest, validate, prepare, PEER
from layer_v24 import run


def read(p):
    return json.loads(p.read_text(encoding='utf8'))


def plan():
    base=OUT/'design.json'
    d=read(base)
    assert sys.version==d['python']
    assert digest(HERE/'bench_v24.py')==d['runner']
    assert all(digest(HERE/k)==h for k,h in d['sources'].items())
    old=read(HERE/'ablation_v2/design.json')
    assert all(digest(PEER/'rl_alns'/k)==old['code'][k] for k in ['state.py','operators.py','problem.py','search.py'])
    for i,v in d['inputs'].items():
        assert prepare(int(i))==v
    jobs=[[rep,i,s,'hybrid'] for rep,i,s,a in d['jobs'] if a=='control']
    spec=dict(base=digest(base),jobs=jobs,selection=d['selection'],
              sources={k:digest(HERE/k) for k in ['layer_v24.py','hybrid_v24.py','verify_layer_v2.py']})
    manifest=OUT/'hybrid_design.json'
    if manifest.exists():
        assert read(manifest)==spec
    else:
        save(manifest,spec)
    return jobs


def main():
    jobs=plan()
    if '--plan' in sys.argv:
        print('Frozen:',len(jobs))
        return
    assert all((OUT/f'r{rep}_{i}_{s}_{a}.json').exists() for rep,i,s,a in read(OUT/'design.json')['jobs'])
    for j,(rep,i,s,a) in enumerate(jobs,1):
        path=OUT/f'r{rep}_{i}_{s}_{a}.json'
        src=INPUT/f'{i}.json'
        if path.exists():
            r=read(path)
        else:
            start=time.process_time()
            r=run(src,seed=s,rounds=ROUNDS,calibrated=True)
            r.update(cpu_including_load=time.process_time()-start,case=f'50_{i}',index=i,variant=a,
                     repetition=rep,sha256=digest(src))
        validate(r)
        ref=read(OUT/f'r{rep}_{i}_{s}_cap.json')
        assert r['initial_routes']==ref['initial_routes']
        assert r['config']==read(OUT/f'r{rep}_{i}_{s}_cap_cool.json')['config']
        if rep==2:
            prior=read(OUT/f'r1_{i}_{s}_{a}.json')
            assert all(r[k]==prior[k] for k in ('history','final_routes','final','initial_routes','events'))
        if not path.exists():
            save(path,r)
            print(j,rep,i,s,a,round(r['seconds'],2),r['final_hubs'],r['final_ok'],flush=True)


if __name__=='__main__':
    main()
