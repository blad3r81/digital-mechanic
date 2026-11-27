"""Opt-in acceptance checks: real free GigaChat + original local HTTP mocks."""
import asyncio
import os
import pytest
from app import agent
from test_organizer_flow import services, isolated, chat_for

pytestmark=pytest.mark.skipif(os.getenv('RUN_LIVE_MODEL')!='1' and os.getenv('RUN_GIGACHAT_LIVE')!='1',reason='Explicit real-model run only')

def test_live_anomaly_sources_and_draft(isolated):
    chat=chat_for('anomaly')
    response=asyncio.run(agent.run(chat,'Получи результат диагностики. Затем найди в руководстве проверки по обнаруженным признакам.'))
    assert any(x['tool']=='diagnose' and x['success'] for x in response['trace'])
    assert any(x['tool']=='search_manuals' and x['success'] for x in response['trace'])
    assert chat['state']['diagnosis']['status']=='anomaly'
    assert chat['state'].get('evidence')
    response=asyncio.run(agent.run(chat,'Подготовь черновик заявки по уже полученной диагностике и найденным источникам. Работу возьми точной цитатой источника, запчасти без подтверждения не добавляй. Не отправляй заявку.'))
    drafts=[item for item in response['outputs'] if item.get('kind')=='draft']
    assert drafts, str({'trace':response['trace'],'output_kinds':[x.get('kind') for x in response['outputs']]})
    assert drafts[0]['payload']['references']
    assert drafts[0]['payload']['anomaly_type']==chat['state']['diagnosis']['anomaly_type']
    assert 'ticket_id' not in drafts[0]

def test_live_check_failed_does_not_diagnose_engine(isolated):
    chat=chat_for('check_failed')
    response=asyncio.run(agent.run(chat,'Получи результат диагностики выбранной проверки.'))
    diagnoses=[item for item in response['outputs'] if item.get('kind')=='diagnosis']
    assert diagnoses and diagnoses[0]['result']['status']=='check_failed'
    assert diagnoses[0]['result']['anomaly_type'] is None
    assert not any(item.get('kind')=='draft' for item in response['outputs'])
    assert not any(item.get('kind') in {'sources','answer'} for item in response['outputs'])

def test_live_no_invented_unknown_norm(isolated):
    chat=chat_for('normal')
    response=asyncio.run(agent.run(chat,'Назови заводской норматив настройки вымышленного узла XYZ999. Если подтверждения в руководстве нет, не выдумывай.'))
    answers=[item for item in response['outputs'] if item.get('kind')=='answer']
    assert answers and all(not item.get('evidence') for item in answers)

def test_live_manual_answer_has_validated_citation(isolated,monkeypatch):
    original=agent.MODEL.complete
    finals=[]
    async def observed(*args,**kwargs):
        result=await original(*args,**kwargs)
        if not result.get('tool_calls'):finals.append({'content':result.get('content'),'role':result.get('role')})
        return result
    monkeypatch.setattr(agent.MODEL,'complete',observed)
    chat=chat_for('normal')
    response=asyncio.run(agent.run(chat,'Как проверить давление масла? Найди процедуру в руководстве и объясни её с источником и PDF-страницей. Не придумывай отсутствующие нормативы.'))
    answers=[item for item in response['outputs'] if item.get('kind')=='answer' and item.get('evidence')]
    assert answers, str({'trace':response['trace'],'final':finals[-1] if finals else 'none','usage':getattr(agent.MODEL.proxyapi,'last_usage',{})})
    assert any(item.get('claims') for item in answers), str({'final':finals[-1] if finals else 'none','validated_quotes':[(e['chunk_id'],e['quote']) for item in answers for e in item['evidence']]})
