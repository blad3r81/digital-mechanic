import asyncio
import json
from app import agent,tools

def test_unverified_reference_and_invented_norm_are_not_shown(monkeypatch):
    source={'chunk_id':123,'quote':'Для проверки используйте контрольный манометр. Давление 0,2 МПа.',
            'manual':'Синтетический источник','manual_id':'synthetic','pdf_page':1}
    answer={'evidence':[{'chunk_id':123,'quote':source['quote']}],
        'claims':[{'kind':'checks','text':'Используйте контрольный манометр.','source_ids':[123]},
                  {'kind':'checks','text':'Установите давление 999 МПа.','source_ids':[123]},
                  {'kind':'checks','text':'Давление 0,2 бар.','source_ids':[123]},
                  {'kind':'risks','text':'Неподтверждённый риск.','source_ids':[456]}]}
    class FakeModel:
        async def complete(self,*args,**kwargs):return {'content':json.dumps(answer)}
    monkeypatch.setattr(agent,'MODEL',FakeModel())
    vehicle=next(iter(tools.VEHICLES.values()))
    chat={'vehicle_id':vehicle['vehicle_id'],'session_id':vehicle['sessions'][0]['session_id'],'state':{'evidence':[source]},'messages':[]}
    result=asyncio.run(agent.run(chat,'Проверка защиты от выдуманного норматива'))
    claims=result['outputs'][0]['claims']
    assert claims[0]['text']=='Используйте контрольный манометр.'
    assert all('999' not in item['text'] and 'бар' not in item['text'] for item in claims)
    assert any(item.get('verbatim') and item['text']==source['quote'] for item in claims)

def test_null_evidence_does_not_crash_or_invent_answer(monkeypatch):
    class FakeModel:
        async def complete(self,*args,**kwargs):return {'content':'{"evidence":null,"claims":null,"insufficient":true}'}
    monkeypatch.setattr(agent,'MODEL',FakeModel())
    vehicle=next(iter(tools.VEHICLES.values()))
    chat={'vehicle_id':vehicle['vehicle_id'],'session_id':vehicle['sessions'][0]['session_id'],'state':{},'messages':[]}
    result=asyncio.run(agent.run(chat,'Неизвестный норматив'))
    assert result['outputs'][0]['evidence']==[]
