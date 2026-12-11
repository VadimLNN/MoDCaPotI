from collections import Counter
from itertools import combinations

import pandas as pd


def calculate(rows, duplicates, last_success):
    result = dict(total=len(rows), duplicates=duplicates, last_success=last_success)
    for key in ('source', 'category', 'grade', 'work_format'):
        result[key] = dict(Counter(row[key] for row in rows).most_common())
    result['market'] = dict(Counter(row.get('market','Unknown') for row in rows))
    result['skills'] = dict(Counter(skill for row in rows for skill in set(row['skills'])).most_common(20))
    result['skill_pairs'] = dict(Counter(' + '.join(pair) for row in rows
                                        for pair in combinations(sorted(set(row['skills'])), 2)).most_common(15))
    salaries = []
    for row in rows:
        amounts = [row[k] for k in ('salary_min', 'salary_max') if row[k] is not None]
        if amounts and row['currency']:
            salaries.append(dict(category=row['category'], grade=row['grade'], currency=row['currency'],
                                 tax_basis={True: 'gross', False: 'net', None: 'unknown'}[row.get('salary_gross')],
                                 value=sum(amounts) / len(amounts)))
    result['salaries'] = {}
    for dimension in ('category', 'grade', 'all'):
        groups = ['currency', 'tax_basis'] + ([] if dimension == 'all' else [dimension])
        result['salaries'][dimension] = (pd.DataFrame(salaries).groupby(groups)['value']
            .agg(median='median', count='count').reset_index().to_dict('records')) if salaries else []
    result['remote_share'] = round(100 * result['work_format'].get('Remote', 0) / len(rows), 1) if rows else 0
    return result
