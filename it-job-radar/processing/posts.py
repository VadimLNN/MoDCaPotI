"""Split public vacancy posts without inventing fields shared by unrelated jobs."""
import re
from types import SimpleNamespace
from urllib.parse import urlsplit

from processing import extraction as ex

JOB_LINK = re.compile(r'^https://(?:hh\.ru/vacancy/|career\.habr\.com/vacancies/|geekjob\.ru/vacancy/|getmatch\.ru/vacancies/|u\.habr\.com/)')


def split_post(text, links, message_id, channel, published_at, filters, source):
    from collectors.telegram import convert
    if any(word in text.lower() for word in filters['exclude']) or re.search(r'\berid\b|#резюме', text, re.I):
        return []
    all_links = list(dict.fromkeys(url for url,title in links if JOB_LINK.match(url)))
    linked = [(url,title) for url,title in links if JOB_LINK.match(url) and ex.category(title,filters['categories']) != 'Other']
    linked = list(dict.fromkeys(linked))
    if len(linked) > 1:
        # A digest's salary/location must not leak from one job into another.
        rows = []
        for i,(url,title) in enumerate(linked,1):
            rows.append(dict(id=f'{channel}/{message_id}/{i}', title=title, company=None, description='',
                salary_min=None,salary_max=None,currency=None,city=None,skills=[],source=source,
                url=url, published_at=published_at.isoformat(), post_part=i,
                origin_url=f'https://t.me/{channel}/{message_id}'))
        return rows
    parts = re.split(r'(?im)(?=^(?:[^\w\n]*\d+[.)]\s*)?(?:вакансия|позиция|должность)\s*[:：—–-])', text)
    blocks = [p.strip() for p in parts if re.match(r'(?i)^(?:[^\w\n]*\d+[.)]\s*)?(?:вакансия|позиция|должность)\s*[:：—–-]', p.strip())]
    if len(blocks) < 2:
        blocks = [text]
    rows = []
    for i,block in enumerate(blocks,1):
        row = convert(SimpleNamespace(message=block,id=message_id,date=published_at),channel,filters)
        if row.get('_rejected'):
            continue
        row['source'] = source
        if len(blocks)>1:
            row['id'] += f'/{i}'
            row['post_part'] = i
        elif len(all_links) == 1:
            row['origin_url'] = row['url']
            row['url'] = all_links[0]
        rows.append(row)
    return rows
