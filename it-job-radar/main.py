"""Collect → normalize → merge → deduplicate → aggregate → publish local JSON."""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter

import yaml

import analytics
from collectors import hh
from processing.deduplication import deduplicate
from processing.normalization import normalize, utcnow
from storage import load, merge, save

ROOT = Path(__file__).resolve().parent


def configuration():
    configs = [yaml.safe_load((ROOT / 'configs' / name).read_text())
               for name in ('sources.yaml', 'skills.yaml', 'filters.yaml')]
    sources, aliases, filters = configs
    h = sources['hh']
    if not (1 <= h['per_page'] <= 100 and 1 <= h['pages'] <= 2000 // h['per_page']
            and 1 <= h['max_details'] <= 2000 and h['interval'] >= .2 and h['timeout'] > 0
            and sources['retention_days'] > 0 and 0 < filters['fuzzy_threshold'] <= 100
            and 1 <= sources['telegram']['limit'] <= 1000 and sources['telegram']['timeout'] > 0):
        raise ValueError('Invalid collection limits in YAML')
    return sources, aliases, filters


def run_source(name, collector, aliases, filters):
    started = perf_counter()
    status = dict(source=name, status='ok', received=0, accepted=0, rejected=0, duplicates=0,
                  last_success=None, errors=[])
    rows = []
    try:
        raw = collector()
        status['received'] = len(raw)
        for item in raw:
            if item.get('_rejected'):
                status['rejected'] += 1
                continue
            try:
                rows.append(normalize(item, aliases, filters))
            except (ValueError, KeyError, TypeError):
                status['rejected'] += 1
        status['accepted'] = len(rows)
        unique, removed = deduplicate(rows, filters['fuzzy_threshold'])
        status['duplicates'] = sum(removed.values())
        status['unique_received'] = len(unique)
        fields = ('title', 'company', 'description', 'city', 'skills', 'currency')
        status['completeness'] = {key: round(sum(bool(r.get(key)) for r in rows) / len(rows), 4)
                                  if rows else None for key in fields}
        status['salary_share'] = (sum(r['salary_min'] is not None or r['salary_max'] is not None
                                     for r in rows) / len(rows)) if rows else None
        if raw and not rows and status['rejected'] and name == 'HH':
            raise ValueError('All HH records invalid')
        rows = unique
        status['last_success'] = utcnow()
    except Exception as error:
        # Do not publish exception messages: they can contain credentials or personal data.
        http_status = getattr(getattr(error, 'response', None), 'status_code', None)
        code = type(error).__name__ + (f' HTTP {http_status}' if http_status else '')
        status.update(status='error', errors=[code], last_success=None)
        rows = []
    status['seconds'] = round(perf_counter() - started, 4)
    return rows, status


def pipeline(output, results, sources, filters, demo=False):
    output = Path(output)
    previous = load(output / 'snapshot.json', None)
    if previous is None:
        previous = dict(vacancies=[], history=[], sources=[], analytics={})
    if previous.get('demo', demo) != demo:
        raise ValueError('Refusing to mix demo and real data')
    old_status = {s['source']: s for s in previous['sources']}
    new, statuses, successful = [], [], set()
    for rows, status in results:
        status = dict(status)
        if status['status'] == 'ok':
            successful.add(status['source'])
            new.extend(rows)
        else:
            status['last_success'] = old_status.get(status['source'], {}).get('last_success')
        statuses.append(status)
    merged = merge(previous['vacancies'], new, sources['retention_days'], successful)
    vacancies, removed = deduplicate(merged, filters['fuzzy_threshold'])
    for status in statuses:
        status['duplicates'] = status.get('duplicates', 0) + removed.get(status['source'], 0)
        status['stored'] = sum(v['source'] == status['source'] for v in vacancies)
    # Last successful source update; failed runs never advance the success timestamp.
    last_success = max((s['last_success'] for s in statuses if s.get('last_success')), default=None)
    duplicate_count = sum(s['duplicates'] for s in statuses)
    stats = analytics.calculate(vacancies, duplicate_count, last_success)
    history = previous['history']
    if successful:
        today = utcnow()[:10]
        point = dict(date=today, total=len(vacancies), sources=stats['source'], duplicates=duplicate_count)
        history = [p for p in history if p['date'] != today] + [point]
    snapshot = dict(schema_version=1, demo=demo, generated_at=utcnow(), vacancies=vacancies,
                    analytics=stats, history=history, sources=statuses)
    # One atomic snapshot is the source of truth for both restore and the website.
    save(output / 'snapshot.json', snapshot)
    for key in ('vacancies', 'analytics', 'history', 'sources'):
        save(output / (key + '.json'), snapshot[key])
    return snapshot


def demo_results(aliases, filters):
    raw = load(ROOT / 'tests/fixtures/demo.json', [])
    # Date-shift explicitly synthetic data to make a demonstration usable at any time.
    for row in raw:
        row['published_at'] = utcnow()
    results = []
    for source in ('HH', 'Telegram'):
        results.append(run_source(source, lambda s=source: [r for r in raw if r['source'] == s], aliases, filters))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--demo', action='store_true', help='Write only to docs/demo')
    parser.add_argument('--output', type=Path, help='Separate output directory (real runs only)')
    args = parser.parse_args()
    if args.demo and args.output:
        parser.error('--demo always writes to docs/demo')
    sources, aliases, filters = configuration()
    if args.demo:
        results = demo_results(aliases, filters)
        output = ROOT / 'docs/demo'
    else:
        from collectors.telegram import collect, configured
        tasks = []
        skipped = []
        for name, enabled, collector in (
            ('HH', sources['hh']['enabled'], lambda: hh.collect(sources['hh'])),
            ('Telegram', sources['telegram']['enabled'] and configured(sources['telegram']),
             lambda: collect(sources['telegram'], filters)),
        ):
            if enabled:
                tasks.append((name, collector))
            else:
                skipped.append(([], dict(source=name, status='skipped', received=0, accepted=0,
                                          rejected=0, duplicates=0, seconds=0, errors=[])))
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(run_source, name, fn, aliases, filters) for name, fn in tasks]
            results = [f.result() for f in futures] + skipped
        output = args.output or ROOT / 'docs/data'
        if output.resolve() == (ROOT / 'docs/demo').resolve():
            parser.error('Real data cannot be written into docs/demo')
    snapshot = pipeline(output, results, sources, filters, demo=args.demo)
    print(json.dumps(dict(total=snapshot['analytics']['total'], sources=snapshot['sources']), ensure_ascii=False))
    return 0 if any(status['status'] == 'ok' for _, status in results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
