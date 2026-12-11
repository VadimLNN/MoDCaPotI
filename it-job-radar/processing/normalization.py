import re
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit

from bs4 import BeautifulSoup
from processing import extraction as ex
from processing.market import classify


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def date(value):
    parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('A timezone is required')
    return parsed.astimezone(timezone.utc).isoformat()


def clean(text):
    soup = BeautifulSoup(text or '', 'html.parser')
    for node in soup(['script', 'style']):
        node.decompose()
    for node in soup.select('a[href]'):
        if re.search(r'^(?:mailto:|tel:|tg:)|https?://(?:t\.me|telegram\.me)/[\w]+/?(?:\?.*)?$', node['href'], re.I):
            node.decompose()
    text = soup.get_text('\n', strip=True)
    text = re.sub(r'(?im)^.*(?:контактное лицо|контакты?\s*[:：]|для отклика|откликнуться\s*[:：]|пишите\s*[:：]|recruiter\s*:).*(?:\n|$)', '', text)
    text = re.sub(r'[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}', '[контакт скрыт]', text)
    text = re.sub(r'https?://(?:t\.me|telegram\.me)/[\w]+/?(?:\?[^\s]*)?(?![\w/])', '[контакт скрыт]', text)
    text = re.sub(r'(?<!\w)@[a-zA-Z][\w]{3,}', '[контакт скрыт]', text)
    text = re.sub(r'(?<!\w)(?:\+\d|8(?=[ (.-]*\d{3}))[\d ()-]{8,}\d', '[контакт скрыт]', text)
    return re.sub(r'[ \t]+', ' ', text).strip()


def normalize(raw, aliases, filters):
    if raw.get('source') not in ('HH', 'Telegram', 'Telegram Web', 'Работа России', 'Хабр Карьера', 'GeekJob', 'SuperJob') or not str(raw.get('id') or '').strip():
        raise ValueError('Missing source identity')
    if raw.get('salary_gross') is not None and not isinstance(raw['salary_gross'], bool):
        raise ValueError('Invalid tax basis')
    if raw.get('grade') not in (None, 'Intern', 'Junior', 'Middle', 'Senior', 'Lead', 'Unknown'):
        raise ValueError('Invalid grade')
    if raw.get('work_format') not in (None, 'Remote', 'Hybrid', 'Office', 'Unknown'):
        raise ValueError('Invalid work format')
    title = clean(raw.get('title'))
    if not title:
        raise ValueError('Missing title')
    parts = urlsplit(raw['url'])
    if parts.scheme != 'https' or not parts.hostname or parts.username or parts.password:
        raise ValueError('Invalid source URL')
    description = clean(raw.get('description'))
    supplied_skills = raw.get('skills') or []
    text = ' '.join([title, description, *supplied_skills])
    salary_min, salary_max = raw.get('salary_min'), raw.get('salary_max')
    for amount in (salary_min, salary_max):
        if amount is not None and (isinstance(amount, bool) or not isinstance(amount, (int, float)) or not 0 <= amount < 1e10):
            raise ValueError('Invalid salary')
    if salary_min is not None and salary_max is not None and salary_min > salary_max:
        raise ValueError('Reversed salary range')
    row = dict(id=str(raw['id']), title=title, company=clean(raw.get('company')) or None,
                description=description, grade=raw.get('grade') or ex.grade(title), salary_min=salary_min,
                salary_max=salary_max, currency={'RUR': 'RUB'}.get(raw.get('currency'), raw.get('currency')),
                city=clean(raw.get('city')) or None,
                work_format=raw.get('work_format') or ex.work_format(description),
                experience=raw.get('experience'), skills=ex.skills(text, aliases),
                category=ex.category(title, filters['categories']), source=raw['source'],
                url=urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip('/'), '', '')),
                published_at=date(raw['published_at']) if raw.get('published_at') else None, collected_at=date(raw.get('collected_at') or utcnow()),
                salary_gross=raw.get('salary_gross'),
                updated_at=date(raw['updated_at']) if raw.get('updated_at') else None,
                country=raw.get('country'), location=clean(raw.get('location')) or None,
                post_part=raw.get('post_part'), origin_url=raw.get('origin_url'))
    row['market'], row['market_evidence'] = classify(row)
    return row
