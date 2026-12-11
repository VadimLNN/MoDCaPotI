"""Collect → normalize → merge → deduplicate → aggregate → publish local JSON."""
import argparse
import json
import os
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter

import yaml

import analytics
from collectors import hh, trudvsem, habr, geekjob, telegram_web, superjob
from processing import extraction as ex
from processing.market import classify
from processing.deduplication import deduplicate, exact_keys
from processing.normalization import normalize, utcnow, clean
from storage import load, merge, save

ROOT = Path(__file__).resolve().parent


def configuration():
    configs = [yaml.safe_load((ROOT / 'configs' / name).read_text())
               for name in ('sources.yaml', 'skills.yaml', 'filters.yaml')]
    sources, aliases, filters = configs
    h = sources['hh']
    t = sources['trudvsem']
    if not (1 <= h['per_page'] <= 100 and 1 <= h['pages'] <= 2000 // h['per_page']
            and 1 <= h['max_details'] <= 2000 and h['interval'] >= .2 and h['timeout'] > 0
            and 1 <= t['per_page'] <= 100 and 1 <= t['pages'] <= 10
            and t['interval'] >= .2 and t['timeout'] > 0
            and sources['retention_days'] > 0 and 0 < filters['fuzzy_threshold'] <= 100
            and 1 <= sources['telegram']['limit'] <= 1000 and sources['telegram']['timeout'] > 0):
        raise ValueError('Invalid collection limits in YAML')
    for key in ('habr','geekjob','telegram_web','superjob'):
        c=sources[key]
        if not (1 <= c['pages'] <= 100 and c['interval'] >= 1 and 0 < c['timeout'] <= 120):
            raise ValueError('Invalid source limits: '+key)
    if any(sources.get(key,{}).get('enabled') for key in ('himalayas','remote_ok','arbeitnow')):
        raise ValueError('International sources are disabled for the Russian market')
    if sources.get('getmatch',{}).get('enabled'):
        raise ValueError('GetMatch has no verified public collection method')
    return sources, aliases, filters


def run_source(name, collector, aliases, filters):
    started = perf_counter()
    status = dict(source=name, status='ok', received=0, accepted=0, rejected=0, duplicates=0,
                  last_success=None, errors=[], foreign_rejected=0, invalid=0)
    rows = []
    try:
        raw = collector()
        if isinstance(raw, dict):
            status.update({key: raw[key] for key in ('status', 'errors', 'channels','posts_received','pages_read') if key in raw})
            raw = raw['items']
        status['received'] = len(raw)
        for item in raw:
            if item.get('_rejected'):
                status['rejected'] += 1
                continue
            if not ex.is_it(item.get('title',''),filters):
                status['rejected'] += 1
                continue
            try:
                row=normalize(item, aliases, filters)
                if row['market']=='Foreign':
                    status['foreign_rejected'] += 1
                    status['rejected'] += 1
                    continue
                rows.append(row)
            except (ValueError, KeyError, TypeError):
                status['rejected'] += 1
                status['invalid'] += 1
        status['accepted'] = len(rows)
        unique, removed = deduplicate(rows, filters['fuzzy_threshold'])
        status['duplicates'] = sum(removed.values())
        status['unique_received'] = len(unique)
        status['russia_confirmed'] = sum(r['market'] in ('Russia','RemoteRussia') for r in unique)
        status['geography_unknown'] = sum(r['market']=='Unknown' for r in unique)
        fields = ('title', 'company', 'description', 'city', 'skills', 'currency')
        status['completeness'] = {key: round(sum(bool(r.get(key)) for r in rows) / len(rows), 4)
                                  if rows else None for key in fields}
        status['salary_share'] = (sum(r['salary_min'] is not None or r['salary_max'] is not None
                                     for r in rows) / len(rows)) if rows else None
        if raw and status['invalid']==len(raw):
            raise ValueError('All records invalid')
        rows = unique
        status['last_success'] = utcnow() if status['status'] in ('ok', 'partial') else None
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
    successful_channels = set()
    for rows, status in results:
        status = dict(status)
        if status['status'] in ('ok', 'partial'):
            if status['status'] == 'ok':
                successful.add(status['source'])
            new.extend(rows)
        else:
            status['last_success'] = old_status.get(status['source'], {}).get('last_success')
        old_channels = {s['channel']: s for s in old_status.get(status['source'], {}).get('channels', [])}
        if 'channels' not in status and old_channels:
            status['channels'] = [dict(c, status='skipped', received=0, errors=status.get('errors', []))
                                  for c in old_channels.values()]
        for channel in status.get('channels', []):
            if channel['status'] == 'ok':
                successful_channels.add((status['source'],channel['channel']))
            else:
                channel['last_success'] = old_channels.get(channel['channel'], {}).get('last_success')
        statuses.append(status)
    current_sources={s['source'] for s in statuses}
    for name, old in old_status.items():
        if name not in current_sources:
            statuses.append(dict(old,status='skipped',received=0,accepted=0,rejected=0,duplicates=0,errors=[]))
    for row in previous['vacancies']:
        row['description']=clean(row.get('description'))
        if row['source'] in ('Хабр Карьера','GeekJob','Telegram Web','Telegram','SuperJob') and row['description'].startswith('Навыки:'):
            row['description_redacted']=True
        if 'market' not in row:
            row['market'],row['market_evidence']=classify(row)
    merged = merge(previous['vacancies'], new, sources['retention_days'], successful, successful_channels)
    vacancies, removed = deduplicate(merged, filters['fuzzy_threshold'])
    for status in statuses:
        status['duplicates'] = status.get('duplicates', 0) + removed.get(status['source'], 0)
        status['stored'] = sum(v['source'] == status['source'] for v in vacancies)
    # Last successful source update; failed runs never advance the success timestamp.
    last_success = max((s['last_success'] for s in statuses if s.get('last_success')), default=None)
    duplicate_count = sum(s['duplicates'] for s in statuses)
    # Publish derived facts and links for third-party boards/posts, not complete reposts.
    for row in vacancies:
        if row['source'] in ('Хабр Карьера','GeekJob','Telegram Web','Telegram','SuperJob'):
            row['dedup_hash']=next((key[1] for key in exact_keys(row) if key[0]=='hash'),None)
            row['description_redacted']=True
            row['description']='Навыки: '+', '.join(row['skills']) if row['skills'] else ''
    stats = analytics.calculate(vacancies, duplicate_count, last_success)
    history = previous['history']
    if successful or successful_channels:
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


def collect_sources(sources, aliases, filters, selected=None):
    from collectors.telegram import collect, configured
    tasks, skipped = [], []
    specs = [
        ('hh','HH',lambda: hh.collect(sources['hh']),True),
        ('trudvsem',trudvsem.SOURCE,lambda: trudvsem.collect(sources['trudvsem'],filters,sources['retention_days']),True),
        ('habr',habr.SOURCE,lambda: habr.collect(sources['habr']),True),
        ('geekjob',geekjob.SOURCE,lambda: geekjob.collect(sources['geekjob']),True),
        ('telegram_web',telegram_web.SOURCE,lambda: telegram_web.collect(sources['telegram_web'],filters),True),
        ('telegram','Telegram',lambda: collect(sources['telegram'],filters),configured(sources['telegram'])),
        ('superjob','SuperJob',lambda: superjob.collect(sources['superjob']),bool(os.getenv('SUPERJOB_API_KEY'))),
    ]
    if selected and selected-set(x[0] for x in specs):
        raise ValueError('Unknown source selection')
    for key,name,fn,ready in specs:
        if selected and key not in selected:
            continue
        if sources[key]['enabled'] and ready:
            tasks.append((name,fn))
        else:
            skipped.append(([],dict(source=name,status='skipped',received=0,accepted=0,rejected=0,
                                   duplicates=0,seconds=0,errors=[])))
    if not selected:
        skipped.append(([],dict(source='GetMatch',status='skipped',received=0,accepted=0,rejected=0,
                               duplicates=0,seconds=0,errors=[],reason=sources['getmatch']['reason'])))
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures=[pool.submit(run_source,name,fn,aliases,filters) for name,fn in tasks]
        return [f.result() for f in futures]+skipped


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--demo',action='store_true',help='Write only to docs/demo')
    parser.add_argument('--output',type=Path,help='Separate output directory (real runs only)')
    parser.add_argument('--sources',help='Comma-separated source keys, e.g. hh,habr,trudvsem')
    parser.add_argument('--probe',action='store_true',help='Small real collection for checking runner access')
    args=parser.parse_args()
    if args.demo and (args.output or args.sources or args.probe):
        parser.error('--demo cannot be combined with real collection options')
    sources,aliases,filters=configuration()
    if args.demo:
        results=demo_results(aliases,filters)
        output=ROOT/'docs/demo'
    else:
        if args.probe:
            sources=deepcopy(sources)
            for key,config in sources.items():
                if isinstance(config,dict):
                    if 'pages' in config:config['pages']=1
                    if 'max_details' in config:config['max_details']=1
                    if 'per_page' in config:config['per_page']=min(config['per_page'],10)
                    if 'queries' in config:config['queries']=config['queries'][:1]
        selected=set(args.sources.split(',')) if args.sources else None
        results=collect_sources(sources,aliases,filters,selected)
        output=args.output or ROOT/('.local/probe' if args.probe else 'docs/data')
        if output.resolve()==(ROOT/'docs/demo').resolve():
            parser.error('Real data cannot be written into docs/demo')
    snapshot=pipeline(output,results,sources,filters,demo=args.demo)
    print(json.dumps(dict(total=snapshot['analytics']['total'],sources=snapshot['sources']),ensure_ascii=False))
    return 0 if any(status['status'] in ('ok','partial') for _,status in results) else 1


if __name__=='__main__':
    raise SystemExit(main())
