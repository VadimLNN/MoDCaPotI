"""Optional official SuperJob API; disabled unless the owner supplies an API key."""
import os
from datetime import datetime, timezone

from collectors.web import Client
from processing import extraction as ex


def collect(config):
    key=os.environ['SUPERJOB_API_KEY']
    rows=[]
    with Client(config) as client:
        client.session.headers['X-Api-App-Id']=key
        for page in range(config['pages']):
            data=client.request('https://api.superjob.ru/2.0/vacancies/',params={
                'catalogues':33,'country':1,'published':1,'count':config['per_page'],'page':page}).json()
            for item in data['objects']:
                rows.append(dict(id=str(item['id']),title=item['profession'],company=item.get('firm_name'),
                    description=item.get('vacancyRichText') or '',city=(item.get('town') or {}).get('title'),
                    country='RU' if (item.get('country') or {}).get('id')==1 else None,
                    salary_min=item.get('payment_from') or None,salary_max=item.get('payment_to') or None,
                    currency=(item.get('currency') or '').upper() or None,skills=[],
                    work_format=ex.work_format((item.get('place_of_work') or {}).get('title','')),
                    source='SuperJob',url=item['link'],
                    published_at=datetime.fromtimestamp(item['date_published'],timezone.utc).isoformat()))
            if not data.get('more'):break
    return rows
