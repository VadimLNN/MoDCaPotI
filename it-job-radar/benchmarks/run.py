"""Offline reproducible experiments; source comparison uses the latest actual snapshot."""
import json
import platform
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median
from time import perf_counter, sleep

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import ROOT, configuration
from processing.deduplication import exact_keys, fuzzy
from processing.normalization import normalize, utcnow
from storage import load, save


def run():
    _, aliases, filters = configuration()
    snapshot = load(ROOT / 'docs/data/snapshot.json', {})
    comparison = dict(snapshot_at=snapshot.get('generated_at'), mode='real', sources=[])
    for status in snapshot.get('sources', []):
        comparison['sources'].append({k: status.get(k) for k in
            ('source','status','received','unique_received','completeness','salary_share','seconds','errors')})
    raw = load(ROOT / 'tests/fixtures/demo.json', [])
    base = normalize(dict(raw[0], id='base', url='https://example.com/base', company='Example Labs',
                          title='Senior Python developer', city='Москва', work_format='Remote',
                          description='Разработка серверной платформы платежей на Python и PostgreSQL. Поддержка API, тестирование, работа в команде. Docker, Git, Linux.'), aliases, filters)
    pairs = load(ROOT / 'benchmarks/pairs.json', [])
    dedup_results=[]
    for method in ('exact','fuzzy','combined'):
        samples=[]
        for _ in range(5):
            tp=fp=fn=tn=0
            started=perf_counter()
            for i, pair in enumerate(pairs):
                a=dict(base,**pair['a'])
                b=dict(base);b.update(id=f'copy-{i}',url=f'https://example.com/copy-{i}');b.update(pair['b'])
                exact=bool(exact_keys(a)&exact_keys(b)) if method!='fuzzy' else False
                predicted=exact or (method!='exact' and fuzzy(a,b,filters['fuzzy_threshold']))
                expected=pair['duplicate']
                tp+=int(predicted and expected);fp+=int(predicted and not expected)
                fn+=int(not predicted and expected);tn+=int(not predicted and not expected)
            samples.append(perf_counter()-started)
        precision=tp/(tp+fp) if tp+fp else 0
        recall=tp/(tp+fn) if tp+fn else 0
        dedup_results.append(dict(method=method,pairs=len(pairs),threshold=filters['fuzzy_threshold'],
                                 tp=tp,fp=fp,fn=fn,tn=tn,precision=precision,recall=recall,
                                 f1=2*precision*recall/(precision+recall) if precision+recall else 0,
                                 median_seconds=median(samples)))
    inputs=(raw*2)
    def task(row):
        sleep(.01)  # Explicit simulation of I/O, no external traffic.
        return normalize(dict(row,collected_at='2026-01-01T00:00:00+00:00'),aliases,filters)
    concurrency=[]
    baseline=None
    expected=None
    for workers in (1,2,4,8):
        durations=[]
        for _ in range(3):
            started=perf_counter()
            if workers==1:
                output=[task(row) for row in inputs]
            else:
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    output=list(pool.map(task,inputs))
            durations.append(perf_counter()-started)
            if expected is None:expected=output
            assert output==expected, 'Parallel and sequential output must agree'
        elapsed=median(durations)
        if baseline is None:baseline=elapsed
        concurrency.append(dict(workers=workers,tasks=len(inputs),median_seconds=elapsed,
                                throughput_per_second=len(inputs)/elapsed,speedup=baseline/elapsed))
    results=dict(generated_at=utcnow(),python=platform.python_version(),platform=platform.platform(),
                 source_comparison=comparison,deduplication=dedup_results,
                 concurrency=dict(mode='simulated I/O: 10 ms/task + normalization',repetitions=3,results=concurrency))
    save(ROOT/'benchmarks/results.json',results)
    print(json.dumps(results,ensure_ascii=False,indent=2))
    return results


if __name__=='__main__':run()
