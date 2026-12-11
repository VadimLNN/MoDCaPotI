import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path


def load(path, default):
    path = Path(path)
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding='utf-8'))  # Corruption must not silently erase history.


def save(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.' + path.name)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as file:
            file.write(payload)
            file.flush()
            os.fsync(file.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def merge(old, new, days, successful_sources, successful_channels=()):
    records = {(row['source'], row['id']): row for row in old}
    records.update({(row['source'], row['id']): row for row in new})
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    def refreshed(row):
        return row['source'] in successful_sources or (row['source'] in ('Telegram', 'Telegram Web')
            and (row['source'],row['id'].split('/')[0].lower()) in successful_channels)
    return [row for row in records.values() if not refreshed(row)
            or datetime.fromisoformat(row.get('updated_at') or row.get('published_at') or row['collected_at']) >= cutoff]
