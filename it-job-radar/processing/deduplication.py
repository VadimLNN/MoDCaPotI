"""Conservative matching: title alone never identifies a vacancy."""
import hashlib
import re
from collections import Counter

from rapidfuzz.fuzz import ratio


def canonical(text):
    return re.sub(r'\s+', ' ', (text or '').casefold()).strip()


def exact_keys(row):
    keys = {('id', row['source'], row['id']), ('url', row['url'], row.get('post_part') if 't.me/' in row['url'] else None)}
    if row.get('dedup_hash'):
        keys.add(('hash',row['dedup_hash']))
    elif row.get('company') and row.get('description') and not row.get('description_redacted'):
        values = [canonical(row.get(k)) for k in ('title', 'company', 'description', 'city', 'grade', 'work_format')]
        keys.add(('hash', hashlib.sha256('\0'.join(values).encode()).hexdigest()))
    return keys


def fuzzy(a, b, threshold=90):
    if a.get('description_redacted') or b.get('description_redacted'):
        return False
    if not a.get('company') or not b.get('company') or not a.get('description') or not b.get('description'):
        return False
    for key in ('city', 'grade', 'work_format'):
        if a.get(key) not in (None, 'Unknown') and b.get(key) not in (None, 'Unknown') and a[key] != b[key]:
            return False
    return (ratio(canonical(a['company']), canonical(b['company'])) >= 95
            and ratio(canonical(a['title']), canonical(b['title'])) >= threshold
            and ratio(canonical(a['description']), canonical(b['description'])) >= threshold)


def deduplicate(rows, threshold=90, method='combined'):
    kept, seen, removed = [], set(), Counter()
    # Keep a complete original over a later digest; same-ID refreshes happen before this step.
    for row in sorted(rows, key=lambda x: (x.get('market') in ('Russia','RemoteRussia'),
                     bool(x.get('company')), bool(x.get('description')) and not x.get('description_redacted'),
                     x['collected_at']), reverse=True):
        keys = exact_keys(row)
        duplicate = method != 'fuzzy' and bool(seen & keys)
        if not duplicate and method != 'exact':
            duplicate = any(fuzzy(row, other, threshold) for other in kept)
        seen.update(keys)
        if duplicate:
            removed[row['source']] += 1
        else:
            kept.append(row)
    return kept, dict(removed)
