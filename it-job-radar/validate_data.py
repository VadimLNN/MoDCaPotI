"""Validate the authoritative snapshot before workflow persistence/deployment."""
import argparse
from pathlib import Path

from storage import load


def validate(path):
    data = load(path, None)
    if not isinstance(data, dict) or data.get('schema_version') != 1 or data.get('demo') is not False:
        raise ValueError('Expected real schema v1 snapshot')
    for key in ('vacancies', 'history', 'sources'):
        if not isinstance(data[key], list):
            raise ValueError('Invalid snapshot section: ' + key)
    if data['analytics']['total'] != len(data['vacancies']):
        raise ValueError('Inconsistent vacancy count')
    ids = [(v['source'], v['id']) for v in data['vacancies']]
    if len(set(ids)) != len(ids):
        raise ValueError('Duplicate source IDs')
    if not all(v.get('url', '').startswith('https://') for v in data['vacancies']):
        raise ValueError('Unsafe vacancy URL')
    return data


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', type=Path)
    validate(parser.parse_args().path)
    print('Snapshot validated')
