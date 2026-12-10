import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest
import requests

from analytics import calculate
from collectors import hh
from collectors.telegram import configured, convert
from main import ROOT, configuration, pipeline, run_source
from processing import extraction as ex
from processing.deduplication import deduplicate, exact_keys, fuzzy
from processing.normalization import normalize, utcnow
from storage import load, merge, save


@pytest.fixture
def config():
    return configuration()


@pytest.fixture
def raw():
    row = load(ROOT / 'tests/fixtures/demo.json', [])[0]
    row['published_at'] = utcnow()
    return row


@pytest.fixture
def row(raw, config):
    return normalize(raw, config[1], config[2])


@pytest.mark.parametrize('text,expected', [
    ('от 100 000 до 150 000 руб', (100000, 150000, 'RUB')),
    ('100–150 тыс руб.', (100000, 150000, 'RUB')),
    ('от 150k RUB', (150000, None, 'RUB')),
    ('до 200 000 ₽', (None, 200000, 'RUB')),
    ('3000–4000 USD', (3000, 4000, 'USD')),
    ('2,5–3k EUR', (2500, 3000, 'EUR')),
    ('120000 ₽', (120000, 120000, 'RUB')),
    ('доход по договоренности', (None, None, None)),
    ('Python 3, опыт 5 лет', (None, None, None)),
    ('5000 USD per year', (None, None, None)),
    ('300–100 тыс RUB', (None, None, None)),
])
def test_salary(text, expected):
    assert ex.salary(text) == expected


@pytest.mark.parametrize('text,expected', [('Senior Python','Senior'),('ведущий разработчик','Senior'),
    ('Junior QA','Junior'),('Middle DevOps','Middle'),('Lead SRE','Lead'),('Стажёр','Intern'),('Разработчик','Unknown')])
def test_grade(text, expected):
    assert ex.grade(text) == expected


@pytest.mark.parametrize('text,expected', [('remote','Remote'),('удалённо','Remote'),
    ('гибрид: офис + удалённо','Hybrid'),('в офисе','Office'),('не указан','Unknown')])
def test_format(text, expected):
    assert ex.work_format(text) == expected


def test_skills_boundaries(config):
    result = ex.skills('JavaScript TypeScript C++ C# golang k8s Postgres GitHub Actions', config[1])
    assert result == sorted(['JavaScript','TypeScript','C++','C#','Go','Kubernetes','PostgreSQL','GitHub Actions'])
    assert not ex.skills('Django javabean cargo github', config[1])


@pytest.mark.parametrize('text,expected', [('Вакансия Python developer',True),('Ищем DevOps',True),
    ('Ищу работу: Python #резюме',False),('Вакансии: запишитесь на курс',False),('Новости компании',False)])
def test_filter(text, expected, config):
    assert ex.relevant(text, config[2]) is expected


def test_normalization(raw, config):
    raw.update(description='<p>Python</p><script>bad()</script> user@example.com +7 (999) 111-22-33',
               currency='RUR', url='https://hh.ru/vacancy/1?utm_source=x#top', company=None)
    result = normalize(raw, config[1], config[2])
    assert result['currency'] == 'RUB'
    assert result['company'] is None
    assert result['url'] == 'https://hh.ru/vacancy/1'
    assert '<' not in result['description'] and 'bad' not in result['description']
    assert 'user@example.com' not in result['description'] and '999' not in result['description']


@pytest.mark.parametrize('field,value', [('url','javascript:alert(1)'),('salary_min',-1),
    ('salary_min',float('nan')),('salary_min',True),('title',''),('published_at','invalid')])
def test_invalid_raw(raw, config, field, value):
    raw[field] = value
    with pytest.raises(ValueError):
        normalize(raw, config[1], config[2])


def test_exact_and_fuzzy(row):
    other = dict(row, id='other', source='Telegram', url='https://t.me/test/2')
    assert exact_keys(row) & exact_keys(other)
    kept, removed = deduplicate([row, other])
    assert len(kept) == 1 and sum(removed.values()) == 1
    other['description'] += ' '
    other['title'] += '.'
    assert fuzzy(row, other)
    assert len(deduplicate([row,other],method='exact')[0]) == 2
    assert len(deduplicate([row,other],method='fuzzy')[0]) == 1
    other['company'] = 'Совсем другая компания'
    assert not fuzzy(row,other)
    other['company'] = row['company']
    other['city'] = 'Другой город'
    assert not fuzzy(row,other)
    other['company'] = None
    assert not fuzzy(row,other)


def test_same_title_is_not_duplicate(row):
    other = dict(row, id='2', url='https://hh.ru/vacancy/2', description='Совершенно другая работа: писать документацию')
    assert len(deduplicate([row,other])[0]) == 2


def test_salary_analytics(row):
    rows = [dict(row,salary_min=100,salary_max=200),dict(row,salary_min=None,salary_max=300),
            dict(row,salary_min=None,salary_max=None),dict(row,salary_min=10,salary_max=20,currency='USD'),
            dict(row,salary_min=1000,salary_max=None,salary_gross=True)]
    stats = calculate(rows,2,'now')
    rub = next(x for x in stats['salaries']['all'] if x['currency']=='RUB' and x['tax_basis']=='unknown')
    assert rub['median'] == 225 and rub['count'] == 2
    assert len(stats['salaries']['all']) == 3
    assert stats['duplicates'] == 2


def test_empty():
    assert calculate([],0,None)['total'] == 0
    assert calculate([],0,None)['salaries']['all'] == []
    assert deduplicate([]) == ([],{})


def test_merge_refresh_and_retention(row):
    stale = dict(row, id='old', published_at=(datetime.now(timezone.utc)-timedelta(days=40)).isoformat())
    updated = dict(row,title='Updated')
    assert merge([row,stale],[updated],30,{'HH'}) == [updated]
    assert merge([stale],[],30,set()) == [stale]


def test_failure_preserves_history(tmp_path, row, config):
    ok = dict(source='HH',status='ok',last_success=utcnow(),received=1,accepted=1,rejected=0)
    first = pipeline(tmp_path,[([row],ok)],config[0],config[2])
    failure = dict(ok,status='error',last_success=None)
    second = pipeline(tmp_path,[([],failure)],config[0],config[2])
    assert second['vacancies'] == first['vacancies']
    assert second['history'] == first['history']
    assert second['analytics']['last_success'] == first['analytics']['last_success']
    assert len(pipeline(tmp_path,[([row],ok)],config[0],config[2])['history']) == 1
    with pytest.raises(ValueError,match='mix'):
        pipeline(tmp_path,[],config[0],config[2],demo=True)


def test_empty_success_does_not_replace_valid_records(tmp_path,row,config):
    ok = dict(source='HH',status='ok',last_success=utcnow())
    pipeline(tmp_path,[([row],ok)],config[0],config[2])
    assert pipeline(tmp_path,[([],ok)],config[0],config[2])['vacancies'] == [row]


def test_corrupt_storage_is_not_overwritten(tmp_path):
    p=tmp_path/'snapshot.json';p.write_text('{broken')
    with pytest.raises(json.JSONDecodeError):load(p,{})
    assert p.read_text()=='{broken'
    p=tmp_path/'valid.json';save(p,{'x':1})
    with pytest.raises(ValueError):save(p,{'x':float('nan')})
    assert load(p,{})=={'x':1}


def test_source_error_does_not_leak_secrets(config):
    def failure():raise RuntimeError('private-token')
    rows,status=run_source('HH',failure,config[1],config[2])
    assert rows==[] and status['status']=='error'
    assert 'private-token' not in json.dumps(status)


def test_hh_pagination_and_timeout(monkeypatch,config):
    h=dict(config[0]['hh'],pages=2,per_page=1,max_details=2,queries=['Python'])
    detail=load(ROOT/'tests/fixtures/hh.json',{})
    responses=[{'items':[{'id':'1'}],'pages':2},detail,{'items':[{'id':'2'}],'pages':2},dict(detail,id='2')]
    session=Mock();session.__enter__=Mock(return_value=session);session.__exit__=Mock(return_value=False)
    session.headers={}
    session.get.side_effect=[Mock(status_code=200,json=Mock(return_value=x)) for x in responses]
    monkeypatch.setattr(hh.requests,'Session',lambda:session);monkeypatch.setattr(hh.time,'sleep',lambda _:None)
    assert len(hh.collect(h))==2
    assert session.get.call_args_list[2].kwargs['params']['page']==1
    assert all(c.kwargs['timeout']==h['timeout'] for c in session.get.call_args_list)


def test_hh_retry_and_forbidden(monkeypatch,config):
    monkeypatch.setattr(hh.time,'sleep',lambda _:None)
    session=Mock(); session.get.side_effect=[Mock(status_code=429,headers={'Retry-After':'1'}),Mock(status_code=200,json=lambda:{'items':[]})]
    assert hh.request(session,'/vacancies',config[0]['hh'])=={'items':[]}
    assert session.get.call_count==2
    denied=Mock(status_code=403);denied.raise_for_status.side_effect=requests.HTTPError('403')
    session.get.side_effect=None;session.get.return_value=denied
    with pytest.raises(requests.HTTPError):hh.request(session,'/vacancies',config[0]['hh'])


def test_telegram_optional(monkeypatch):
    for key in ('TELEGRAM_API_ID','TELEGRAM_API_HASH','TELEGRAM_STRING_SESSION'):monkeypatch.delenv(key,raising=False)
    assert not configured({'channels':['testjobs']})


def test_telegram_convert(config):
    message=Mock(message='Вакансия: Senior Python developer\nКомпания: Учебная\nГород: Москва\nУдалённо, 100–150 тыс руб',id=42,date=datetime.now(timezone.utc))
    row=convert(message,'testjobs',config[2])
    assert row['company']=='Учебная' and row['salary_max']==150000 and row['work_format']=='Remote'
    assert row['url']=='https://t.me/testjobs/42'
    message.message='Ищу работу #резюме'
    assert convert(message,'testjobs',config[2])=={'_rejected':True}


def test_irrelevant_non_it(config):
    assert not ex.relevant('Вакансия: повар, требуется опыт', config[2])


@pytest.mark.parametrize('text,expected', [('$3000–4000',(3000,4000,'USD')),('EUR 2500',(2500,2500,'EUR'))])
def test_currency_prefix(text,expected):
    assert ex.salary(text)==expected


def test_duplicate_stats_within_source(raw,config,tmp_path):
    rows,status=run_source('HH',lambda:[raw,raw],config[1],config[2])
    assert len(rows)==1 and status['duplicates']==1
    snapshot=pipeline(tmp_path,[(rows,status)],config[0],config[2])
    assert snapshot['analytics']['duplicates']==1


def test_validate_snapshot(row,config,tmp_path):
    from validate_data import validate
    pipeline(tmp_path,[([row],dict(source='HH',status='ok',last_success=utcnow()))],config[0],config[2])
    assert validate(tmp_path/'snapshot.json')['analytics']['total']==1
    save(tmp_path/'snapshot.json',{'demo':True,'schema_version':1})
    with pytest.raises(ValueError):validate(tmp_path/'snapshot.json')


def test_long_retry_after_stops(monkeypatch, config):
    from email.utils import format_datetime
    monkeypatch.setattr(hh.time, 'sleep', lambda _: None)
    response = Mock(status_code=429, headers={'Retry-After': format_datetime(datetime.now(timezone.utc)+timedelta(hours=1))})
    response.raise_for_status.side_effect = requests.HTTPError('429', response=response)
    session = Mock(); session.get.return_value = response
    with pytest.raises(requests.HTTPError):
        hh.request(session, '/vacancies', config[0]['hh'])
    assert session.get.call_count == 1


@pytest.mark.parametrize('field,value', [('source','Unknown'),('id',''),('salary_gross','yes'),('grade','Expert'),('work_format','sometimes')])
def test_schema_enums(raw,config,field,value):
    raw[field]=value
    with pytest.raises(ValueError):
        normalize(raw,config[1],config[2])
