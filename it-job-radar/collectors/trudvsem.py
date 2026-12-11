"""Open vacancy data from Работа России. Contact fields are never retained."""
import re
import time
from datetime import datetime, timedelta, timezone

import requests

from processing import extraction as ex
from collectors.web import Client, error_name, result

BASE = 'https://opendata.trudvsem.ru/api/v1/vacancies'
SOURCE = 'Работа России'


def convert(item):
    published = item['creation-date']
    if len(published) == 10:
        published += 'T00:00:00+00:00'  # Source provides only a calendar date.
    addresses = (item.get('addresses') or {}).get('address') or []
    location = addresses[0].get('location', '') if addresses else ''
    city = re.search(r'(?:^|,\s*)г\.?\s+([^,]+)', location)
    currency = (item.get('currency') or '').strip('«» .').upper()
    currency = {'РУБ': 'RUB', 'RUR': 'RUB', '₽': 'RUB'}.get(currency, currency)
    if not re.fullmatch(r'[A-Z]{3}', currency):
        currency = None
    low, high = item.get('salary_min'), item.get('salary_max')
    low = low if low and low > 0 else None
    high = high if high and high > 0 else None
    salary = (item.get('salary') or '').lower()
    if salary.startswith('от ') and ' до ' not in salary:
        high = None
    elif salary.startswith('до '):
        low = None
    experience = (item.get('requirement') or {}).get('experience')
    skills = [s if isinstance(s, str) else s.get('name', '') for s in item.get('skills') or []]
    return dict(id=item['id'], title=item['job-name'], company=(item.get('company') or {}).get('name'),
                description='\n'.join(item.get(k) or '' for k in ('duty', 'requirements', 'qualification')) if item.get('source') != 'Вакансия интернет ресурса' else '',
                country='RU', location=(item.get('region') or {}).get('name'),
                salary_min=low, salary_max=high, currency=currency, city=city[1].strip() if city else None,
                work_format=ex.work_format(item.get('schedule') or ''),
                experience=f'От {experience} лет' if experience is not None else None,
                skills=skills, source=SOURCE, url=item['vac_url'], published_at=published,
                updated_at=item.get('date_modify'))


def collect(config, filters, days):
    rows, errors, pages_read = [], [], 0
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime('%Y-%m-%dT%H:%M:%SZ')
    queries = ([{'industry': config['industry']}] if config.get('industry') else []) + [{'text':q} for q in config['queries']]
    with Client(config) as client:
        for query in queries:
            seen_pages = set()
            for page in range(config['pages']):
                try:
                    response = client.request(BASE, params=dict(query,limit=config['per_page'],offset=page,modifiedFrom=since))
                    data = response.json()
                    if str(data.get('status')) != '200':
                        raise ValueError('Open data API reported failure')
                    items = data['results']['vacancies']
                    fingerprint = tuple(x['vacancy']['id'] for x in items)
                    if fingerprint in seen_pages:
                        raise ValueError('Repeated page')
                    seen_pages.add(fingerprint)
                    pages_read += 1
                    for entry in items:
                        item = entry['vacancy']
                        if not ex.is_it(item.get('job-name',''),filters):
                            rows.append({'_rejected':True})
                            continue
                        rows.append(convert(item))
                    if len(items) < config['per_page'] or (page+1)*config['per_page'] >= int(data.get('meta',{}).get('total',10000)):
                        break
                except (requests.RequestException, ValueError, KeyError) as error:
                    if not rows:
                        raise
                    errors.append(error_name(error))
                    break
    return result(rows,errors,pages_read=pages_read)
