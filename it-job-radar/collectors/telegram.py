"""Optional public-channel reader. Authentication is a separate command."""
import asyncio
import os
import re

from processing import extraction as ex


def configured(config):
    return bool(config['channels'] and all(os.getenv(name) for name in
                ('TELEGRAM_API_ID', 'TELEGRAM_API_HASH', 'TELEGRAM_STRING_SESSION')))


def convert(message, channel, filters):
    text = message.message or ''
    if not ex.relevant(text, filters):
        return {'_rejected': True}
    lines = [line.strip(' #*') for line in text.splitlines() if line.strip()]
    title = ex.labeled(text, 'должность|позиция|position|вакансия')
    if not title:
        title = next((line for line in lines if ex.category(line, filters['categories']) != 'Other'), None)
    if not title:
        return {'_rejected': True}
    low, high, currency = ex.salary(text)
    return dict(id=f'{channel}/{message.id}', title=title[:250], description=text,
                grade=ex.grade(ex.labeled(text, 'грейд|уровень|level') or title),
                company=ex.labeled(text, 'компания|company'), city=ex.labeled(text, 'город|локация|location'),
                salary_min=low, salary_max=high, currency=currency, skills=[],
                work_format=ex.work_format(text), experience=None, source='Telegram',
                url=f'https://t.me/{channel}/{message.id}', published_at=message.date.isoformat())


async def read(config, filters):
    from telethon import TelegramClient
    from telethon.sessions import StringSession
    client = TelegramClient(StringSession(os.environ['TELEGRAM_STRING_SESSION']),
                            int(os.environ['TELEGRAM_API_ID']), os.environ['TELEGRAM_API_HASH'],
                            flood_sleep_threshold=0, request_retries=0, connection_retries=1)
    try:
        await client.connect()
        if not await client.is_user_authorized():
            raise RuntimeError('Telegram authorization required')
        rows = []
        for channel in config['channels']:
            if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{3,31}', channel):
                raise ValueError('Only public channel usernames are allowed')
            entity = await client.get_entity(channel)
            if not getattr(entity, 'broadcast', False) or not getattr(entity, 'username', None):
                raise ValueError('Only public broadcast channels are allowed')
            async for message in client.iter_messages(entity, limit=config['limit'], wait_time=1):
                rows.append(convert(message, channel, filters))
        return rows
    finally:
        await client.disconnect()


def collect(config, filters):
    return asyncio.run(asyncio.wait_for(read(config, filters), timeout=config['timeout']))
