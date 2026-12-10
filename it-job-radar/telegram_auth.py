"""Run interactively once; write a private StringSession file, never print it."""
import asyncio
import os
from pathlib import Path

from telethon import TelegramClient
from telethon.sessions import StringSession


async def main():
    target = Path(__file__).resolve().parent / '.telegram-session'
    # Exclusive creation prevents accidentally replacing an existing working session.
    fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        async with TelegramClient(StringSession(), int(os.environ['TELEGRAM_API_ID']),
                                  os.environ['TELEGRAM_API_HASH']) as client:
            with os.fdopen(fd, 'w') as stream:
                fd = None
                stream.write(client.session.save())
    except BaseException:
        if fd is not None:
            os.close(fd)
        target.unlink(missing_ok=True)
        raise
    print('Сессия сохранена в .telegram-session (0600). Не добавляйте её в Git.')


if __name__ == '__main__':
    asyncio.run(main())
