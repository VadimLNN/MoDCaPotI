"""Public HH API. No HTML scraping, captcha bypass or hidden endpoints."""
import os
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import requests

BASE = 'https://api.hh.ru'


def request(session, path, config, **params):
    for attempt in range(3):
        time.sleep(config['interval'])
        response = session.get(BASE + path, params=params, timeout=config['timeout'])
        if response.status_code in (429, 502, 503, 504) and attempt < 2:
            retry = response.headers.get('Retry-After', '')
            delay = 2 ** (attempt + 1)
            if retry.isdigit():
                delay = float(retry)
            elif retry:
                try:
                    delay = max(0, (parsedate_to_datetime(retry) - datetime.now(timezone.utc)).total_seconds())
                except (ValueError, TypeError):
                    pass
            if delay > 60:
                response.raise_for_status()
            time.sleep(delay)
            continue
        response.raise_for_status()
        return response.json()
    raise RuntimeError('HH retries exhausted')


def convert(item):
    salary = item.get('salary') or {}
    formats = {x['id'] for x in item.get('work_format') or []}
    work_format = ('Hybrid' if 'HYBRID' in formats or {'REMOTE', 'ON_SITE'} <= formats else
                   'Remote' if 'REMOTE' in formats else 'Office' if 'ON_SITE' in formats else None)
    if not work_format and (item.get('schedule') or {}).get('id') == 'remote':
        work_format = 'Remote'
    return dict(id=item['id'], title=item['name'], company=(item.get('employer') or {}).get('name'),
                description=item.get('description', ''), salary_min=salary.get('from'),
                salary_max=salary.get('to'), currency=salary.get('currency'), salary_gross=salary.get('gross'),
                city=(item.get('area') or {}).get('name'), country='RU', work_format=work_format,
                experience=(item.get('experience') or {}).get('name'),
                skills=[x['name'] for x in item.get('key_skills') or []], source='HH',
                url=item['alternate_url'], published_at=item['published_at'])


def collect(config):
    rows, seen = [], set()
    with requests.Session() as session:
        session.headers['HH-User-Agent'] = (os.getenv('HH_USER_AGENT') or 'ITJobRadar/1.0 (+https://github.com/VadimLNN/MoDCaPotI)')
        session.headers['User-Agent'] = session.headers['HH-User-Agent']
        for query in config['queries']:
            for page in range(min(config['pages'], 2000 // config['per_page'])):
                data = request(session, '/vacancies', config, text=query, page=page,
                               per_page=config['per_page'], area=113, order_by='publication_time')
                for item in data['items']:
                    if item['id'] in seen:
                        continue
                    if len(rows) >= config['max_details']:
                        return rows
                    seen.add(item['id'])
                    try:
                        detail = request(session, '/vacancies/' + str(item['id']), config)
                    except requests.HTTPError as error:
                        if error.response.status_code == 404:
                            continue  # Vacancy removed between search and detail request.
                        raise
                    rows.append(convert(detail))
                if page + 1 >= data['pages']:
                    break
    return rows
