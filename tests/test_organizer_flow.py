"""Real HTTP calls to the unmodified organizer services, with an isolated DB."""
import asyncio
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

import httpx
import pytest
from fastapi import HTTPException
from app import store, tools
from app.config import MANUALS

ROOT=Path(__file__).resolve().parents[1]

@pytest.fixture(scope='module')
def services():
    children=[]
    urls=[]
    try:
        for name in ['mock_ml','mock_toir']:
            with socket.socket() as sock:
                sock.bind(('127.0.0.1',0))
                port=sock.getsockname()[1]
            child=subprocess.Popen([sys.executable,'-m','uvicorn',f'vendor.organizer_mock.{name}.app:app',
                '--host','127.0.0.1','--port',str(port),'--log-level','error'],cwd=ROOT,
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            children.append(child)
            url=f'http://127.0.0.1:{port}'
            with httpx.Client(trust_env=False,timeout=1) as client:
                for attempt in range(80):
                    if child.poll() is not None:raise RuntimeError('Organizer service did not start')
                    try:
                        if client.get(url+'/health').status_code==200:break
                    except httpx.HTTPError:pass
                    time.sleep(.1)
                else:raise RuntimeError('Organizer service startup timeout')
            urls.append(url)
        yield urls
    finally:
        for child in children:
            child.terminate()
            child.wait(timeout=10)

@pytest.fixture
def isolated(tmp_path,monkeypatch,services):
    monkeypatch.setattr(store,'DB_PATH',tmp_path/'test.sqlite')
    monkeypatch.setattr(tools,'ML_URL',services[0])
    monkeypatch.setattr(tools,'TOIR_URL',services[1])
    store.init()

def chat_for(status):
    for vehicle in tools.VEHICLES.values():
        for session in vehicle['sessions']:
            if session['status']==status:
                cid=store.create('test-owner',vehicle['vehicle_id'],session['session_id'])
                return store.get('test-owner',cid)
    raise AssertionError('Required organizer scenario missing')

@pytest.mark.parametrize('status',['normal','anomaly','check_failed'])
def test_real_diagnosis_contract_and_engine(isolated,status):
    chat=chat_for(status)
    result=asyncio.run(tools.diagnose(chat))
    assert result['result']['status']==status
    assert result['engine_model']==tools.VEHICLES[chat['vehicle_id']]['engine_model']
    assert result['synthetic'] is True
    if status=='check_failed':
        assert result['result']['anomaly_type'] is None
        assert result['result']['confidence'] is None
        with pytest.raises(HTTPException) as error:tools.draft_ticket(chat,[1])
        assert error.value.status_code==409
    if status=='normal':
        with pytest.raises(HTTPException):tools.draft_ticket(chat,[1])

def test_confirmed_ticket_uses_real_receipt_and_no_double_submit(isolated,services):
    chat=chat_for('anomaly')
    asyncio.run(tools.diagnose(chat))
    sources=tools.search_manuals(chat,'топливная аппаратура проверка форсунок')
    assert sources['evidence']
    evidence=sources['evidence'][0]
    with httpx.Client(trust_env=False) as client:
        before=client.get(services[1]+'/health').json()['tickets']
        draft=tools.draft_ticket(chat,[evidence['chunk_id']])
        assert client.get(services[1]+'/health').json()['tickets']==before
        assert set(draft['payload'])=={'vehicle_id','session_id','anomaly_type','conclusion','urgency','operations','spare_parts','references'}
        created=asyncio.run(tools.confirm_ticket(chat,draft['draft_id']))
        repeated=asyncio.run(tools.confirm_ticket(chat,draft['draft_id']))
        assert created['ticket_id'].startswith('TKT-')
        assert created['ticket_id']==repeated['ticket_id']
        assert client.get(services[1]+'/health').json()['tickets']==before+1
    persisted=store.get('test-owner',chat['id'])
    assert persisted['drafts'][0]['ticket_id']==created['ticket_id']

def test_changed_diagnosis_blocks_old_draft(isolated):
    chat=chat_for('anomaly')
    asyncio.run(tools.diagnose(chat))
    source=tools.search_manuals(chat,'топливная аппаратура проверка форсунок')['evidence'][0]
    draft=tools.draft_ticket(chat,[source['chunk_id']])
    chat['state']['diagnosis']['status']='check_failed'
    with pytest.raises(HTTPException) as error:asyncio.run(tools.confirm_ticket(chat,draft['draft_id']))
    assert error.value.status_code==409

def test_unsubstantiated_operations_are_rejected(isolated):
    chat=chat_for('anomaly')
    asyncio.run(tools.diagnose(chat))
    source=tools.search_manuals(chat,'топливная аппаратура проверка форсунок')['evidence'][0]
    with pytest.raises(HTTPException) as error:
        tools.draft_ticket(chat,[source['chunk_id']],operations=['Синтетическая неподтверждённая операция XYZ123'])
    assert error.value.status_code==422

def test_unrelated_manual_procedure_cannot_become_a_fuel_system_ticket(isolated):
    chat=chat_for('anomaly');asyncio.run(tools.diagnose(chat))
    assert chat['state']['diagnosis']['anomaly_type']=='F08'
    source={'chunk_id':999999,'manual':'Тест','pdf_page':1,'quote':'Проверить затяжку крышек коренных подшипников.'}
    chat['state']['evidence']=[source]
    with pytest.raises(HTTPException) as error:tools.draft_ticket(chat,[source['chunk_id']])
    assert error.value.status_code==422

def test_all_six_manuals_indexed_and_engine_filter_is_enforced():
    assert {row['manual_id'] for row in tools.SEARCH.rows}=={manual['id'] for manual in MANUALS}
    engines={engine for manual in MANUALS for engine in manual['engines']}
    for engine in engines:
        allowed={manual['id'] for manual in MANUALS if engine in manual['engines']}
        evidence=tools.SEARCH.search(engine,'давление масла')
        assert evidence
        for source in evidence:
            assert source['manual_id'] in allowed
            assert source['pdf_page']>=1
            assert source['quote'].strip()

def test_history_isolation_and_thirty_day_expiry(isolated):
    chat=chat_for('normal')
    assert store.get('another-owner',chat['id']) is None
    with store.db() as connection:
        connection.execute('UPDATE chats SET expires=? WHERE id=?',(time.time()-1,chat['id']))
    assert store.get('test-owner',chat['id']) is None
    store.cleanup()
    with store.db() as connection:
        assert connection.execute('SELECT COUNT(*) FROM chats WHERE id=?',(chat['id'],)).fetchone()[0]==0
