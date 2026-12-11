import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from telethon.errors import FloodWaitError

from collectors import telegram, trudvsem
from main import configuration, pipeline, run_source
from processing.normalization import normalize, utcnow
from storage import load
from main import ROOT


@pytest.fixture
def configs():
    return configuration()


@pytest.fixture
def message():
    return SimpleNamespace(id=42, date=datetime.now(timezone.utc), message='Вакансия: Python developer\nКомпания: Example\nЗарплата: от 100 тыс RUB')


def test_channel_names():
    assert telegram.channels({'channels':['@Example_jobs','https://t.me/EXAMPLE_jobs/','other_jobs']}) == ['example_jobs','other_jobs']


@pytest.mark.parametrize('name',['https://evil.example/jobs','https://t.me/+invite','-12345678','test','https://t.me/jobs_name/42'])
def test_channel_rejects_nonpublic_names(name):
    with pytest.raises(ValueError):telegram.channels({'channels':[name]})


def test_telegram_formatted_fields(message, configs):
    message.message = ('📌 **Вакансия:** Python developer\n🏢 **Компания:** Example\n'
                       '📍 Локация — Москва\nГрейд: Senior\nОпыт работы: от 3 лет\n'
                       'Формат работы: гибрид\nБонус на питание: 1000 RUB\nЗарплата: 150–200 тыс RUB')
    row=telegram.convert(message,'test_jobs',configs[2])
    assert row['title']=='Python developer' and row['company']=='Example'
    assert row['city']=='Москва' and row['grade']=='Senior' and row['experience']=='от 3 лет'
    assert row['salary_min']==150000 and row['salary_max']==200000 and row['work_format']=='Hybrid'


def test_telegram_skips_hashtag_heading(message, configs):
    message.message='#вакансия #DevOps #remote\nSenior DevOps engineer\nКомпания: Example'
    assert telegram.convert(message,'test_jobs',configs[2])['title']=='Senior DevOps engineer'


@pytest.fixture
def client(monkeypatch):
    import telethon
    import telethon.sessions
    for name,value in [('TELEGRAM_API_ID','123'),('TELEGRAM_API_HASH','private-hash'),('TELEGRAM_STRING_SESSION','private-session')]:
        monkeypatch.setenv(name,value)
    client=SimpleNamespace(connect=AsyncMock(),disconnect=AsyncMock(),is_user_authorized=AsyncMock(return_value=True))
    monkeypatch.setattr(telethon,'TelegramClient',lambda *a,**k:client)
    monkeypatch.setattr(telethon.sessions,'StringSession',lambda value:value)
    return client


def test_telegram_channel_failure_is_isolated(monkeypatch,client,message,configs):
    cfg=dict(configs[0]['telegram'],channels=['first_jobs','broken_jobs','third_jobs'])
    item=telegram.convert(message,'first_jobs',configs[2])
    reader=AsyncMock(side_effect=[[item],ValueError('private exception'),[dict(item,id='third_jobs/42')]])
    monkeypatch.setattr(telegram,'read_channel',reader)
    result=telegram.collect(cfg,configs[2])
    assert result['status']=='partial' and len(result['items'])==2
    assert [s['status'] for s in result['channels']]==['ok','error','ok']
    assert result['errors']==['broken_jobs: ValueError']
    client.disconnect.assert_awaited_once()


def test_flood_stops_further_requests(monkeypatch,client,message,configs):
    cfg=dict(configs[0]['telegram'],channels=['first_jobs','flood_jobs','third_jobs'])
    reader=AsyncMock(side_effect=[[telegram.convert(message,'first_jobs',configs[2])],FloodWaitError(request=None,capture=120)])
    monkeypatch.setattr(telegram,'read_channel',reader)
    result=telegram.collect(cfg,configs[2])
    assert result['status']=='partial' and reader.await_count==2
    assert result['channels'][1]['retry_after_seconds']==120
    assert result['channels'][2]['status']=='skipped'
    assert len(result['items'])==1


def test_timeout_keeps_completed_channel(monkeypatch,client,message,configs):
    cfg=dict(configs[0]['telegram'],channels=['first_jobs','slow_jobs','third_jobs'],timeout=.03)
    async def reader(client,name,*args):
        if name=='first_jobs':return [telegram.convert(message,name,configs[2])]
        await asyncio.sleep(1)
    monkeypatch.setattr(telegram,'read_channel',reader)
    result=telegram.collect(cfg,configs[2])
    assert result['status']=='partial' and len(result['items'])==1
    assert result['channels'][1]['errors']==['TimeoutError']
    assert result['channels'][2]['status']=='skipped'
    client.disconnect.assert_awaited_once()


def test_no_interactive_login(client, configs):
    client.is_user_authorized.return_value=False
    with pytest.raises(RuntimeError,match='authorization'):
        telegram.collect(dict(configs[0]['telegram'],channels=['test_jobs']),configs[2])
    client.disconnect.assert_awaited_once()


def test_private_channel_rejected(configs):
    client=SimpleNamespace(get_entity=AsyncMock(return_value=SimpleNamespace(broadcast=False,username='test_jobs')))
    with pytest.raises(ValueError,match='public broadcast'):
        asyncio.run(telegram.read_channel(client,'test_jobs',configs[0]['telegram'],configs[2]))


def test_partial_pipeline_keeps_failed_channel(tmp_path, configs):
    base=load(ROOT/'tests/fixtures/demo.json',[])[0]
    stale=(datetime.now(timezone.utc)-timedelta(days=40)).isoformat()
    old=[]
    for i,name in enumerate(('first_jobs','broken_jobs')):
        old.append(normalize(dict(base,source='Telegram',id=f'{name}/1',url=f'https://t.me/{name}/1',
                                  company=f'Company {i}',published_at=stale),configs[1],configs[2]))
    # Seed without expiring records (a previous failed refresh).
    from storage import save
    save(tmp_path/'snapshot.json',dict(demo=False,vacancies=old,history=[],analytics={},sources=[
        dict(source='Telegram',last_success='2026-01-01T00:00:00+00:00',channels=[
            dict(channel='broken_jobs',last_success='2026-01-01T00:00:00+00:00')])]))
    result=dict(items=[dict(base,source='Telegram',id='first_jobs/2',url='https://t.me/first_jobs/2',published_at=utcnow())],
                status='partial',errors=['broken_jobs: ValueError'],channels=[
                    dict(channel='first_jobs',status='ok',last_success=utcnow(),errors=[]),
                    dict(channel='broken_jobs',status='error',last_success=None,errors=['ValueError'])])
    rows,status=run_source('Telegram',lambda:result,configs[1],configs[2])
    assert status['status']=='partial' and status['last_success']
    snapshot=pipeline(tmp_path,[(rows,status)],configs[0],configs[2])
    assert {r['id'] for r in snapshot['vacancies']}=={'broken_jobs/1','first_jobs/2'}
    assert len(snapshot['history'])==1
    assert snapshot['sources'][0]['channels'][1]['last_success']=='2026-01-01T00:00:00+00:00'


@pytest.fixture
def vacancy():
    return {'id':'test-1','job-name':'Python программист','company':{'name':'Example','email':'private@example.com'},
            'creation-date':'2020-01-02','date_modify':utcnow(),'vac_url':'https://trudvsem.ru/vacancy/card/test/1',
            'salary':'от 100000','salary_min':100000,'salary_max':100000,'currency':'«руб.»',
            'duty':'Создавать API','requirements':'Python PostgreSQL','requirement':{'experience':3},
            'addresses':{'address':[{'location':'Новосибирская область, г. Новосибирск, улица Тестовая, 1'}]},
            'schedule':'Удаленная работа','contact_person':'Private Name','contact_list':[]}


def test_trudvsem_normalization_and_updated_retention(vacancy,configs):
    from storage import merge
    row=normalize(trudvsem.convert(vacancy),configs[1],configs[2])
    assert row['source']==trudvsem.SOURCE and row['city']=='Новосибирск'
    assert row['salary_min']==100000 and row['salary_max'] is None and row['currency']=='RUB'
    assert row['published_at']=='2020-01-02T00:00:00+00:00' and row['updated_at']
    assert 'private' not in str(row).lower() and row['work_format']=='Remote'
    assert merge([], [row],30,{trudvsem.SOURCE})==[row]


def test_trudvsem_pagination(monkeypatch,vacancy,configs):
    session=Mock();session.__enter__=Mock(return_value=session);session.__exit__=Mock(return_value=False);session.headers={}
    session.get.side_effect=[Mock(json=lambda:{'status':'200','results':{'vacancies':[{'vacancy':vacancy}]}}),
                             Mock(json=lambda:{'status':'200','results':{'vacancies':[]}})]
    monkeypatch.setattr(trudvsem.requests,'Session',lambda:session);monkeypatch.setattr(trudvsem.time,'sleep',lambda _:None)
    cfg=dict(configs[0]['trudvsem'],industry=None,queries=['Python'],per_page=1,pages=3)
    assert len(trudvsem.collect(cfg,configs[2],30)['items'])==1
    assert [c.kwargs['params']['offset'] for c in session.get.call_args_list]==[0,1]
    assert all(c.kwargs['timeout']==(10,cfg['timeout']) and c.kwargs['params']['modifiedFrom'] for c in session.get.call_args_list)


def test_trudvsem_body_error_is_not_empty_success(monkeypatch,configs):
    session=Mock();session.__enter__=Mock(return_value=session);session.__exit__=Mock(return_value=False);session.headers={}
    session.get.return_value.json.return_value={'status':'500','results':{'vacancies':[]}}
    monkeypatch.setattr(trudvsem.requests,'Session',lambda:session);monkeypatch.setattr(trudvsem.time,'sleep',lambda _:None)
    with pytest.raises(ValueError):trudvsem.collect(configs[0]['trudvsem'],configs[2],30)


def test_skipped_telegram_keeps_channel_history(tmp_path, configs):
    from storage import save
    last='2026-01-01T00:00:00+00:00'
    save(tmp_path/'snapshot.json',dict(demo=False,vacancies=[],history=[],analytics={},sources=[
        dict(source='Telegram',last_success=last,channels=[dict(channel='test_jobs',status='ok',last_success=last)])]))
    result=pipeline(tmp_path,[([],dict(source='Telegram',status='skipped',errors=[]))],configs[0],configs[2])
    assert result['sources'][0]['channels'][0]['last_success']==last
    assert result['sources'][0]['channels'][0]['status']=='skipped'
