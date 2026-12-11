"""Deterministic extraction: unknown facts stay unknown."""
import re


def skills(text, aliases):
    return sorted(name for name, variants in aliases.items() if any(
        re.search(r'(?<![\w+#])' + re.escape(alias) + r'(?![\w+#])', text, re.I)
        for alias in variants))


def grade(text):
    for value, pattern in [
        ('Lead', r'\b(lead|teamlead|тимлид|руководитель)\b'),
        ('Senior', r'\b(senior|sr|сеньор|синьор|ведущий)\b'),
        ('Middle', r'\b(middle|mid|мидл)\b'),
        ('Junior', r'\b(junior|jr|джуниор|джун)\b'),
        ('Intern', r'\b(intern|trainee|стаж[её]р)\b'),
    ]:
        if re.search(pattern, text, re.I):
            return value
    return 'Unknown'


def work_format(text):
    if re.search(r'гибрид|hybrid', text, re.I):
        return 'Hybrid'
    if re.search(r'удал[её]н|remote|дистанционн', text, re.I):
        return 'Remote'
    if re.search(r'офис|office|on.?site', text, re.I):
        return 'Office'
    return 'Unknown'


def category(title, patterns):
    return next((name for name, regexes in patterns.items()
                 if any(re.search(p, title, re.I) for p in regexes)), 'Other')


def relevant(text, filters):
    lower = text.lower()
    return ((category(text, filters['categories']) != 'Other' or bool(re.search(r'\bit[ -]support\b|техподдержк', lower)))
            and any(word in lower for word in filters['vacancy_markers'])
            and not any(word in lower for word in filters['exclude']))


def salary(text):
    # shortcut: only explicit currencies and monthly/non-periodic amounts; extend for hourly rates.
    if re.search(r'(?:/|в\s+|per\s+)(?:час|hour|год|year)|hourly|annually', text, re.I):
        return None, None, None
    number = r'\d+(?:[ \u00a0\u202f]\d{3})*(?:[.,]\d+)?'
    unit = r'(?:k|к|тыс\.?)'
    text = re.sub(rf'(USD|EUR|\$|€)\s*({number}(?:\s*{unit})?(?:\s*[-–—]\s*{number}(?:\s*{unit})?)?)',
                  lambda m: m[2] + ' ' + m[1], text, flags=re.I)
    currency = r'(?:₽|руб\.?|rub|rur|usd|\$|eur|€|kzt|₸|byn)'
    pattern = (rf'(?P<prefix>от|до|from|up to)?\s*(?P<a>{number})\s*(?P<ua>{unit})?'
               rf'(?:\s*(?:[-–—]|до|to)\s*(?P<b>{number})\s*(?P<ub>{unit})?)?\s*(?P<c>{currency})(?!\w)')
    match = re.search(pattern, text, re.I)
    if not match:
        return None, None, None
    def value(key, suffix):
        raw = match[key]
        if raw is None:
            return None
        result = float(re.sub(r'\s', '', raw).replace(',', '.'))
        return result * (1000 if suffix else 1)
    a = value('a', match['ua'] or (match['ub'] if match['b'] else None))
    b = value('b', match['ub'] or match['ua'])
    cur = match['c'].upper().rstrip('.')
    cur = {'₽': 'RUB', 'РУБ': 'RUB', 'RUR': 'RUB', '$': 'USD', '€': 'EUR', '₸': 'KZT'}.get(cur, cur)
    if b is not None and a > b:
        return None, None, None
    if (match['prefix'] or '').lower() in ('до', 'up to'):
        return None, a, cur
    if b is None and (match['prefix'] or '').lower() not in ('от', 'from'):
        b = a
    return a, b, cur


def labeled(text, names):
    match = re.search(rf'(?im)^\s*(?:{names})\s*[:：—–-]\s*([^\n]+)', text)
    return match[1].strip() if match else None


def is_it(title, filters):
    return category(title,filters['categories']) != 'Other' or bool(re.search(
        r'техни[чч]еск.{0,8}поддерж|техподдерж|\bIT[ -]|\bИТ[ -]|\bDBA\b|баз данных|системн.{0,8}аналитик|бизнес.{0,5}аналитик|аналитик.{0,8}данных|\bSOC\b', title,re.I))
