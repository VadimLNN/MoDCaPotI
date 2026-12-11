"""Eligibility for Russian candidates; language and salary currency are not evidence."""
import re
from pathlib import Path

import yaml

RULES = yaml.safe_load((Path(__file__).resolve().parents[1] / 'configs/market.yaml').read_text())


def contains(text, variants):
    return next((value for value in variants if re.search(r'(?<!\w)' + re.escape(value) + r'(?!\w)', text, re.I)), None)


def classify(row):
    location = ' '.join(str(row.get(k) or '') for k in ('city', 'location', 'country'))
    text = '\n'.join(str(row.get(k) or '') for k in ('title', 'description'))
    if re.search(r'(?:кроме|за пределами|не из|не рассматриваем.{0,30}|outside|excluding|except)\s*(?:России|РФ|Russia)|РФ\s+(?:не рассматриваем|нельзя)', text, re.I):
        return 'Foreign', 'В тексте явно исключены кандидаты из РФ'
    explicit = re.search(r'(?:удал[её]н\w*|remote|работать|кандидат\w*)[^\n.]{0,80}(?:из России|из РФ|по России|в России|Russia allowed)|(?:из любой страны|из любой точки мира|worldwide|anywhere in the world)', text, re.I)
    if explicit and (row.get('work_format') == 'Remote' or re.search(r'удал[её]н|remote', text, re.I)):
        return 'RemoteRussia', 'Явно указана удалённая работа из РФ или любой страны'
    country = str(row.get('country') or '').upper()
    domestic = contains(location, RULES['russian_cities']) or contains(location, ['Россия', 'Russia', 'Российская Федерация', 'РФ'])
    if country in ('RU', 'RUS') or domestic:
        return 'Russia', 'География вакансии: ' + (domestic or 'RU')
    foreign = contains(location, RULES['foreign_locations'])
    if country and country not in ('RU', 'RUS') or foreign:
        if row.get('work_format') == 'Remote':
            return 'Unknown', 'Удалённо, но доступность для кандидатов из РФ не подтверждена'
        return 'Foreign', 'Зарубежная локация: ' + (foreign or country)
    return 'Unknown', 'Недостаточно явных сведений о географии'
