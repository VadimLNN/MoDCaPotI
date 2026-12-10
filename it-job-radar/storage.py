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


def merge(old, new, days, successful_sources):
    records = {(row['source'], row['id']): row for row in old}
    records.update({(row['source'], row['id']): row for row in new})
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    return [row for row in records.values() if row['source'] not in successful_sources
            or datetime.fromisoformat(row['published_at']) >= cutoff]
