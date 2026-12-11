"""Public Habr Career JSON list, HTML fallback and JobPosting JSON-LD details."""
import json
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from collectors.web import Client, SourceError, error_name, result
from processing import extraction as ex

BASE = 'https://career.habr.com'
SOURCE = 'Хабр Карьера'


def jobposting(html):
    soup = BeautifulSoup(html, 'html.parser')
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(script.string or script.get_text())
        except (ValueError, TypeError):
            continue
        nodes = data if isinstance(data, list) else data.get('@graph', [data])
        for node in nodes:
            if node.get('@type') == 'JobPosting':
                return node
    return None


def convert(item):
    salary = item.get('salary') or {}
    places = [x['title'] for x in item.get('locations', [])]
    return dict(id=str(item['id']), title=item['title'], company=(item.get('company') or {}).get('title'),
                description='', salary_min=salary.get('from'), salary_max=salary.get('to'),
                currency=(salary.get('currency') or '').upper() or None,
                city=', '.join(places) or None, work_format='Remote' if item.get('remoteWork') else 'Unknown',
                grade=item.get('qualification') or 'Unknown', skills=[x['title'] for x in item.get('skills', [])],
                source=SOURCE, url=urljoin(BASE, item['href']), published_at=item['publishedDate']['date'],
                updated_at=item['publishedDate']['date'])


def html_list(html):
    soup = BeautifulSoup(html, 'html.parser')
    cards = soup.select('.vacancy-card')
    if not cards:
        raise SourceError('Missing vacancy cards')
    rows = []
    for card in cards:
        title = card.select_one('.vacancy-card__title-link')
        company = card.select_one('.vacancy-card__company')
        date = card.select_one('time[datetime]')
        if not title or not date:
            continue
        low, high, currency = ex.salary(card.get_text(' ', strip=True))
        places = [x.get_text(' ', strip=True) for x in card.select('.chip-with-icon__text')]
        rows.append(dict(id=title['href'].rstrip('/').split('/')[-1], title=title.get_text(' ',strip=True),
                         company=company.get_text(' ',strip=True) if company else None,
                         description='', salary_min=low, salary_max=high, currency=currency,
                         city=', '.join(places) or None, skills=[x.get_text(' ',strip=True) for x in card.select('.vacancy-card__skills-chip')],
                         source=SOURCE, url=urljoin(BASE,title['href']), published_at=date['datetime']))
    return rows


def collect(config):
    rows, errors, details = [], [], 0
    mode = 'json'
    with Client(config) as client:
        for page in range(1, config['pages'] + 1):
            try:
                if mode == 'json':
                    try:
                        response = client.get(BASE + '/api/frontend/vacancies', params=dict(type='all',sort='date',per_page=50,page=page))
                        data = response.json()
                        if not isinstance(data, dict) or not isinstance(data.get('list'), list):
                            raise ValueError('Unexpected list schema')
                        batch = [convert(x) for x in data['list'] if not x.get('archived')]
                    except requests.HTTPError as error:
                        if error.response.status_code not in (404, 410):
                            raise  # A blocked source is not bypassed via another interface.
                        mode = 'html'
                    except SourceError:
                        raise
                    except (ValueError, TypeError):
                        mode = 'html'
                if mode == 'html':
                    batch = html_list(client.get(BASE + '/vacancies', params={'page':page,'type':'all'}).text)
                if not batch:
                    break
                for row in batch:
                    if details < config['max_details']:
                        try:
                            ld = jobposting(client.get(row['url']).text)
                            details += 1
                            if ld:
                                row['description'] = ld.get('description') or ''
                                if ld.get('datePosted'):
                                    date = ld['datePosted']
                                    row['published_at'] = date + 'T00:00:00+00:00' if len(date)==10 else date
                        except requests.RequestException as error:
                            errors.append('detail: ' + error_name(error))
                            details = config['max_details']
                            if getattr(getattr(error,'response',None),'status_code',None) in (403,429):
                                rows.append(row)
                                return result(rows, errors)
                    rows.append(row)
                if mode == 'json' and page >= data['meta']['totalPages']:
                    break
            except (requests.RequestException, ValueError, KeyError) as error:
                errors.append(error_name(error))
                break
    return result(rows, errors)
