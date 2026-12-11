from datetime import datetime, timezone
from unittest.mock import Mock

import pytest
import requests

from main import configuration, run_source
from collectors import habr, geekjob, telegram_web
from collectors.web import Client, SourceError
from processing.market import classify
from processing.normalization import clean, normalize
from processing.deduplication import deduplicate
from processing.posts import split_post


@pytest.mark.parametrize('row,expected',[
    ({'city':'Москва'},'Russia'),
    ({'country':'RU'},'Russia'),
    ({'city':'Минск','work_format':'Office'},'Foreign'),
    ({'city':'Warsaw, Poland','work_format':'Remote'},'Unknown'),
    ({'description':'Python developer, зарплата 200000 RUB','work_format':'Remote'},'Unknown'),
    ({'description':'Удалённо из России','work_format':'Remote'},'RemoteRussia'),
    ({'description':'Remote, work from anywhere in the world','work_format':'Remote'},'RemoteRussia'),
    ({'city':'Москва','description':'Удалённо, но только за пределами РФ','work_format':'Remote'},'Foreign'),
])
def test_market_evidence(row,expected):
    assert classify(row)[0]==expected


def test_contact_redaction():
    text='<p>Python Docker</p><p>Контактное лицо: Иван Тестов</p><p>user@example.com @recruiter +7 (999) 123-45-67</p><a href="https://t.me/person">Анна</a>'
    result=clean(text)
    assert 'Python' in result
    for secret in ('Иван','Тестов','example.com','recruiter','999','Анна','t.me/person'):
        assert secret not in result


def test_digest_does_not_share_salary_or_geography():
    _,aliases,filters=configuration()
    links=[('https://career.habr.com/vacancies/1','Python Backend developer'),
           ('https://career.habr.com/vacancies/2','Frontend developer')]
    rows=split_post('Вакансии: Москва 200000 RUB',links,10,'test_jobs',datetime.now(timezone.utc),filters,'Telegram Web')
    assert len(rows)==2
    assert all(r['city'] is None and r['salary_min'] is None for r in rows)
    assert len(deduplicate([normalize(r,aliases,filters) for r in rows])[0])==2


def test_multiple_text_jobs_same_message_survive_dedup():
    _,aliases,filters=configuration()
    text='Вакансия: Python Backend developer\nКомпания: First\nГород: Москва\nЗарплата: 100000 RUB\n\nВакансия: Frontend developer\nКомпания: Second\nГород: Казань\nЗарплата: 200000 RUB'
    rows=split_post(text,[],99,'test_jobs',datetime.now(timezone.utc),filters,'Telegram Web')
    assert len(rows)==2
    assert [r['salary_min'] for r in rows]==[100000,200000]
    assert rows[0]['url']==rows[1]['url']
    assert len(deduplicate([normalize(r,aliases,filters) for r in rows])[0])==2


def test_post_ad_is_rejected():
    _,_,filters=configuration()
    assert split_post('Вакансия Python developer. #реклама курс erid',[],1,'test_jobs',datetime.now(timezone.utc),filters,'Telegram Web')==[]


def test_web_preview_cursor_and_links():
    _,_,filters=configuration()
    html='''<div class="tgme_widget_message" data-post="test_jobs/55"><a><time datetime="2026-12-10T12:00:00+00:00"></time></a>
    <div class="tgme_widget_message_text">Вакансия: Python Backend developer<br>Компания: Example<br>Город: Москва<br>Зарплата: 100000 RUB<br><a href="https://hh.ru/vacancy/123">Отклик</a></div></div><a class="tme_messages_more" href="/s/test_jobs?before=55">Previous</a>'''
    rows,cursor,count,latest=telegram_web.parse_page(html,'test_jobs',filters)
    assert cursor=='55' and count==1 and latest
    assert rows[0]['url']=='https://hh.ru/vacancy/123'
    assert rows[0]['city']=='Москва'


def test_no_preview_not_empty_success():
    with pytest.raises(SourceError):telegram_web.parse_page('<h1>Contact admin</h1>','test_jobs',configuration()[2])


def test_habr_uses_actual_salary_only():
    item=dict(id=1,href='/vacancies/1',title='Backend developer',company={'title':'Example'},
              salary={'from':None,'to':None,'currency':None},predictedSalary={'from':200000},
              locations=[{'title':'Москва'}],skills=[{'title':'Python'}],remoteWork=True,
              publishedDate={'date':'2026-12-10T12:00:00+03:00'})
    row=habr.convert(item)
    assert row['salary_min'] is None and row['currency'] is None
    assert row['work_format']=='Remote' and row['city']=='Москва'


def test_habr_html_and_jsonld():
    html='''<div class="vacancy-card"><a class="vacancy-card__title-link" href="/vacancies/1">Backend developer</a><time datetime="2026-12-10T00:00:00+00:00"></time><div class="vacancy-card__company">Example</div></div>'''
    assert habr.html_list(html)[0]['title']=='Backend developer'
    assert habr.jobposting('<script type="application/ld+json">{"@type":"JobPosting","title":"Python"}</script>')['title']=='Python'
    assert habr.jobposting('<html>no schema</html>') is None


def test_geekjob_public_html_pagination():
    links,next_url=geekjob.parse_list('<a href="/vacancy/abc123">Python</a><a href="/vacancy/abc123">Example</a><a rel="next" href="/vacancies?page=2">Next</a>')
    assert links==['https://geekjob.ru/vacancy/abc123']
    assert next_url=='https://geekjob.ru/vacancies?page=2'
    with pytest.raises(SourceError):geekjob.parse_list('<a href="/vacancy/1">Python</a><a rel="next" href="https://evil.example/">Next</a>')


def test_geekjob_unknown_date_stays_unknown():
    row=geekjob.parse_detail('<main><h1>Python developer</h1><p>Удалённо</p></main>','https://geekjob.ru/vacancy/a')
    assert row['published_at'] is None
    normalized=normalize(row,*configuration()[1:])
    assert normalized['published_at'] is None and normalized['market']=='Unknown'


def test_robots_disallows_private_routes(monkeypatch):
    session=Mock();session.headers={}
    response=Mock(status_code=200,text='User-agent: *\nDisallow: /api/\n')
    session.get.return_value=response
    monkeypatch.setattr('collectors.web.requests.Session',lambda:session)
    monkeypatch.setattr('collectors.web.time.sleep',lambda _:None)
    with Client({'interval':2,'timeout':10}) as client:
        with pytest.raises(SourceError):client.get('https://getmatch.ru/api/vacancies')
    assert session.get.call_count==1


def test_http_forbidden_not_retried(monkeypatch):
    session=Mock();session.headers={}
    response=Mock(status_code=403);response.raise_for_status.side_effect=requests.HTTPError('403',response=response)
    session.get.return_value=response
    monkeypatch.setattr('collectors.web.requests.Session',lambda:session)
    monkeypatch.setattr('collectors.web.time.sleep',lambda _:None)
    with Client({'interval':2,'timeout':10}) as client:
        with pytest.raises(requests.HTTPError):client.request('https://example.com/vacancies')
    assert session.get.call_count==1


def test_foreign_rejected_without_failing_source():
    _,aliases,filters=configuration()
    raw=dict(id='1',source='Хабр Карьера',title='Backend developer',city='Berlin',country='DE',
             work_format='Office',url='https://career.habr.com/vacancies/1',published_at='2026-12-10T00:00:00+00:00')
    rows,status=run_source('Хабр Карьера',lambda:[raw],aliases,filters)
    assert rows==[] and status['status']=='ok' and status['foreign_rejected']==1


def test_digest_does_not_replace_confirmed_original():
    _,aliases,filters=configuration()
    base=dict(id='1',source='Хабр Карьера',title='Backend developer',company='Example',city='Москва',
              description='Python application development',url='https://career.habr.com/vacancies/1',
              published_at='2026-12-10T00:00:00+00:00',collected_at='2026-12-10T01:00:00+00:00')
    original=normalize(base,aliases,filters)
    digest=normalize(dict(base,source='Telegram Web',id='jobs/1',company=None,city=None,description='',collected_at='2026-12-10T02:00:00+00:00'),aliases,filters)
    assert deduplicate([digest,original])[0]==[original]


def test_public_summaries_do_not_create_false_duplicates():
    from processing.deduplication import exact_keys, fuzzy
    _,aliases,filters=configuration()
    base=dict(id='1',source='Хабр Карьера',title='Backend developer',company='Example',city='Москва',
              description='Навыки: Python',url='https://career.habr.com/vacancies/1',published_at='2026-12-10T00:00:00+00:00')
    a=normalize(base,aliases,filters);a['description_redacted']=True
    b=dict(a,id='2',url='https://career.habr.com/vacancies/2')
    assert not exact_keys(a)&exact_keys(b)
    assert not fuzzy(a,b)


def test_geekjob_numbered_pages_do_not_jump_to_last():
    html='<a href="/vacancy/1">Python</a><a href="/vacancies/2">2</a><a href="/vacancies/3">3</a><a href="/vacancies/5">chevron_right</a>'
    assert geekjob.parse_list(html)[1]=='https://geekjob.ru/vacancies/2'
    assert geekjob.parse_list(html,'https://geekjob.ru/vacancies/2')[1]=='https://geekjob.ru/vacancies/3'


def test_geekjob_header_fields_ignore_related_jobs():
    html='''<article class="vacancy"><section class="main"><header><h1>DevOps Engineer</h1><h5 class="company-name"><a href="/company/1">Example</a></h5><div class="location">Москва, Россия</div><div class="category">Сеньор</div><div class="jobinfo"><span class="jobformat">Работа в офисе</span><span class="salary">400 000 ₽</span></div></header><div id="vacancy-description">Python Linux</div></section></article><aside>Remote, 999999 USD</aside>'''
    row=geekjob.parse_detail(html,'https://geekjob.ru/vacancy/1')
    assert row['company']=='Example' and row['city']=='Москва'
    assert row['salary_min']==400000 and row['currency']=='RUB'
    assert row['work_format']=='Office' and row['grade']=='Senior'
    assert row['description']=='Python Linux'


def test_habr_changed_json_schema_falls_back_to_public_html(monkeypatch):
    client=Mock();client.__enter__=Mock(return_value=client);client.__exit__=Mock(return_value=False)
    html='<div class="vacancy-card"><a class="vacancy-card__title-link" href="/vacancies/1">Backend developer</a><time datetime="2026-12-10T00:00:00+00:00"></time></div>'
    client.get.side_effect=[Mock(json=lambda:{'unrecognized':[]}),Mock(text=html)]
    monkeypatch.setattr(habr,'Client',lambda config:client)
    out=habr.collect({'pages':1,'max_details':0})
    assert len(out['items'])==1 and out['status']=='ok'
    assert client.get.call_args_list[1].args[0]=='https://career.habr.com/vacancies'
