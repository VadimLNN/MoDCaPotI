"""Optional public-channel reader with independent channel outcomes."""
import asyncio
import os
import re
from time import monotonic

from processing import extraction as ex
from processing.normalization import utcnow


def channels(config):
    result = []
    for value in config['channels']:
        name = re.sub(r'^(?:https://t\.me/|@)', '', value.strip()).rstrip('/').lower()
        if not re.fullmatch(r'[a-z][a-z0-9_]{4,31}', name):
            raise ValueError('Only public channel usernames are allowed')
        if name not in result:
            result.append(name)
    return result


def configured(config):
    return bool(config['channels'] and all(os.getenv(name) for name in
                ('TELEGRAM_API_ID', 'TELEGRAM_API_HASH', 'TELEGRAM_STRING_SESSION')))


def convert(message, channel, filters):
    text = message.message or ''
    if not ex.relevant(text, filters):
        return {'_rejected': True}
    # Emoji/bullets and Markdown labels are common in vacancy channels.
    text = re.sub(r'(?m)^[^\w#\n]*(?=\w|#)', '', text)
    text = text.replace('**', '').replace('__', '')
    lines = [line.strip(' *') for line in text.splitlines() if line.strip()]
    title = ex.labeled(text, 'должность|позиция|position|вакансия')
    quoted = re.search(r'(?:Требуется|вакансия)\s*[«"]([^»"]+)', text, re.I)
    if not title and quoted:
        title = quoted[1]
    if not title:
        title = next((line for line in lines if not line.startswith('#')
                      and ex.category(line, filters['categories']) != 'Other'), None)
    if not title or ex.category(title, filters['categories']) == 'Other':
        return {'_rejected': True}
    low, high, currency = ex.salary(ex.labeled(text, 'зарплата|salary|вилка|компенсация') or text)
    return dict(id=f'{channel}/{message.id}', title=title[:250], description=text,
                grade=ex.grade(ex.labeled(text, 'грейд|уровень|level') or title),
                company=ex.labeled(text, 'компания|company') or (re.search(r'Компания\s*«([^»]+)»', text)[1] if re.search(r'Компания\s*«([^»]+)»', text) else None), city=ex.labeled(text, 'город|локация|location'), location=text.splitlines()[0][:250],
                salary_min=low, salary_max=high, currency=currency, skills=[],
                work_format=ex.work_format(ex.labeled(text, 'формат(?: работы)?|work format') or text),
                experience=ex.labeled(text, 'опыт(?: работы)?|experience'), source='Telegram',
                url=f'https://t.me/{channel}/{message.id}', published_at=message.date.isoformat())


async def read_channel(client, name, config, filters):
    entity = await client.get_entity(name)
    if not getattr(entity, 'broadcast', False) or not getattr(entity, 'username', None):
        raise ValueError('Only public broadcast channels are allowed')
    from processing.posts import split_post
    rows = []
    async for message in client.iter_messages(entity, limit=config['limit'], wait_time=1):
        parsed = split_post(message.message or '',[],message.id,name,message.date,filters,'Telegram')
        rows.extend(parsed or [{'_rejected':True}])
    return rows


async def read(config, filters):
    from telethon import TelegramClient
    from telethon.errors import FloodWaitError
    from telethon.sessions import StringSession
    names = channels(config)
    client = TelegramClient(StringSession(os.environ['TELEGRAM_STRING_SESSION']),
                            int(os.environ['TELEGRAM_API_ID']), os.environ['TELEGRAM_API_HASH'],
                            flood_sleep_threshold=0, request_retries=0, connection_retries=1)
    deadline = monotonic() + config['timeout']
    rows, outcomes = [], []
    stopped = None
    try:
        await asyncio.wait_for(client.connect(), timeout=config['timeout'])
        if not await asyncio.wait_for(client.is_user_authorized(), timeout=max(.001, deadline-monotonic())):
            raise RuntimeError('Telegram authorization required')
        for name in names:
            status = dict(channel=name, status='error', received=0, last_success=None, errors=[])
            remaining = deadline - monotonic()
            if stopped or remaining <= 0:
                status.update(status='skipped', errors=[stopped or 'TimeoutError'])
            else:
                try:
                    items = await asyncio.wait_for(read_channel(client, name, config, filters), timeout=remaining)
                    rows.extend(items)
                    status.update(status='ok', received=len(items), last_success=utcnow())
                except FloodWaitError as error:
                    stopped = 'FloodWaitError'
                    status.update(errors=[stopped], retry_after_seconds=error.seconds)
                except Exception as error:
                    status['errors'] = [type(error).__name__]
            outcomes.append(status)
    finally:
        try:
            await asyncio.wait_for(client.disconnect(), timeout=5)
        except (TimeoutError, ConnectionError, OSError):
            pass  # Disconnect failure must not discard completed channels.
    ok = sum(s['status'] == 'ok' for s in outcomes)
    return dict(items=rows, channels=outcomes, status='ok' if ok == len(names) else 'partial' if ok else 'error',
                errors=[f"{s['channel']}: {error}" for s in outcomes for error in s['errors']])


def collect(config, filters):
    return asyncio.run(read(config, filters))
