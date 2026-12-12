"""One supplementary serial pair, not included in the parallel sample means."""
from bench_v26 import OUT, INPUT, ARMS, design, digest, measured, path, read, save, verify


def main():
    assert read(OUT/'design.json') == design()
    output = OUT/'serial_spot.json'
    if output.exists():
        print(read(output))
        return
    i, s = 10, 42
    src = INPUT/f'{i}.json'
    timings = {}
    for a in ARMS:
        job = [i, s, a]
        r = measured(src, s, a)
        r.update(job=job, sha=digest(src))
        verify(job, r)
        assert r['candidate_sha'] == read(path(job))['candidate_sha']
        timings[a] = dict(cpu=r['cpu'], wall=r['wall'], cost=r['final']['objective'])
        print(a, timings[a], flush=True)
    save(output, dict(case=i, seed=s, rounds=100, timings=timings, source=digest(OUT/'design.json')))


if __name__ == '__main__':
    main()
