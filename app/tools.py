import json
import secrets
import time
import httpx
from fastapi import HTTPException
from . import store
from .config import ML_URL, TOIR_URL, VEHICLES_PATH
from .rag import Search

VEHICLES={v['vehicle_id']:v for v in json.loads(VEHICLES_PATH.read_text(encoding='utf-8'))['vehicles']}
SEARCH=Search()

def vehicle_pair(vehicle_id,session_id):
    v=VEHICLES.get(vehicle_id)
    if not v or not any(s['session_id']==session_id for s in v['sessions']):
        raise HTTPException(404,'Машина или проверка не найдена.')
    return v

async def diagnose(chat):
    v=vehicle_pair(chat['vehicle_id'],chat['session_id'])
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            r=await client.post(ML_URL+'/diagnose',json={'vehicle_id':chat['vehicle_id'],'session_id':chat['session_id']})
        r.raise_for_status()
        from vendor.organizer_mock.mock_ml.app import DiagnoseResponse
        result=DiagnoseResponse.model_validate(r.json()).model_dump()
    except (httpx.HTTPError,ValueError):
        raise HTTPException(502,'Сервис диагностики недоступен или вернул неверные данные.')
    if (result['vehicle_id'],result['session_id'])!=(chat['vehicle_id'],chat['session_id']):
        raise HTTPException(502,'Сервис вернул результат другой проверки.')
    status=result['status']
    if status=='check_failed':
        result.update(anomaly_type=None,anomaly_title=None,anomaly_score=None,confidence=None)
        text='Проверка не выполнена. Заключение о двигателе не формируется. Повторите запись.'
    elif status=='normal':
        if result['anomaly_type'] is not None:raise HTTPException(502,'Противоречивый результат диагностики.')
        text='Значимых отклонений не обнаружено. Продолжайте эксплуатацию по регламенту ТО.'
    else:
        if not result['anomaly_type'] or result['signal_quality']=='bad':raise HTTPException(502,'Противоречивый результат диагностики.')
        text='Предполагаемое отклонение: '+result['anomaly_title']+'. Требуется проверка механиком.'
    chat['state']['diagnosis']=result
    chat['state']['evidence']=[]
    store.state(chat['id'],chat['state'])
    return {'kind':'diagnosis','text':text,'result':result,'engine_model':v['engine_model'],'synthetic':True,
            'limitation':'confidence — уверенность ML в результате проверки, а не вероятность конкретной поломки. Данные Mock ML синтетические.'}

def search_manuals(chat,query):
    v=vehicle_pair(chat['vehicle_id'],chat['session_id'])
    evidence=SEARCH.search(v['engine_model'],query)
    # Keep evidence by chunk id so later unrelated questions cannot substitute a source.
    known={x['chunk_id']:x for x in chat['state'].get('evidence',[])}
    known.update({x['chunk_id']:x for x in evidence})
    chat['state']['evidence']=list(known.values())[-20:]
    store.state(chat['id'],chat['state'])
    return {'kind':'sources','query':query,'engine_model':v['engine_model'],'evidence':evidence,
            'text':'Найдены фрагменты руководства. Проверьте контекст и таблицы на оригинале страницы.' if evidence else 'В руководствах для этого двигателя достаточных данных не найдено. Норматив или разрешение на движение не сформированы; требуется дефектовка.'}

def draft_ticket(chat,chunk_ids,operations=None,spare_parts=None,urgency='medium'):
    d=chat['state'].get('diagnosis',{})
    if d.get('status')!='anomaly':raise HTTPException(409,'Заявка допустима только после результата «отклонение».')
    if urgency not in {'low','medium','high'}:raise HTTPException(422,'Неверный приоритет.')
    evidence={e['chunk_id']:e for e in chat['state'].get('evidence',[])}
    if not chunk_ids or any(i not in evidence for i in chunk_ids):
        raise HTTPException(422,'Сначала найдите и выберите подтверждающие фрагменты руководства.')
    selected=[evidence[i] for i in dict.fromkeys(chunk_ids)]
    # All technical work and parts must be verbatim source fragments, never free-form LLM inventions.
    ops=operations or ['Дефектовка по руководству: '+e['quote'] for e in selected[:1]]
    parts=spare_parts or []
    source='\n'.join(e['quote'] for e in selected)
    if any(op.removeprefix('Дефектовка по руководству: ') not in source or len(op.strip())<8 for op in ops):
        raise HTTPException(422,'Работы должны подтверждаться выбранным фрагментом руководства.')
    if any(p not in source or len(p.strip())<3 for p in parts):raise HTTPException(422,'Запчасти не подтверждены источником.')
    payload={'vehicle_id':chat['vehicle_id'],'session_id':chat['session_id'],'anomaly_type':d['anomaly_type'],
             'conclusion':'Предполагаемое отклонение: '+d['anomaly_title']+'. Признаки Mock ML: '+d['description']+'. Требуется дефектовка, причина не подтверждена.',
             'urgency':urgency,'operations':ops,'spare_parts':parts,
             'references':[{'manual':e['manual'],'pdf_page':e['pdf_page']} for e in selected]}
    draft_id=secrets.token_urlsafe(24)
    with store.db() as c:
        c.execute('INSERT INTO drafts VALUES (?,?,?,?,?,?)',(draft_id,chat['id'],json.dumps(payload,ensure_ascii=False),'pending',None,time.time()))
    return {'kind':'draft','draft_id':draft_id,'payload':payload,'text':'Проверьте состав заявки. Отправка произойдёт только после отдельного подтверждения. Приоритет выбран для дефектовки и не является оценкой вероятности отказа.'}

async def confirm_ticket(chat,draft_id):
    # Atomic transition: double clicks cannot issue duplicate requests. No automatic retry after timeout.
    with store.db() as c:
        row=c.execute('SELECT * FROM drafts WHERE id=? AND chat_id=?',(draft_id,chat['id'])).fetchone()
        if not row:raise HTTPException(404,'Черновик не найден.')
        if row['status']=='created':return {'kind':'ticket','ticket_id':row['ticket_id'],'text':'Заявка уже создана.'}
        if row['status']!='pending':raise HTTPException(409,'Статус отправки требует проверки. Повторная отправка заблокирована.')
        payload=json.loads(row['payload'])
        diagnosis=chat['state'].get('diagnosis',{})
        if diagnosis.get('status')!='anomaly' or diagnosis.get('anomaly_type')!=payload['anomaly_type']:
            raise HTTPException(409,'Диагностика изменилась. Подготовьте новый черновик.')
        updated=c.execute("UPDATE drafts SET status='sending' WHERE id=? AND status='pending'",(draft_id,))
        if updated.rowcount!=1:raise HTTPException(409,'Заявка уже отправляется.')
    try:
        async with httpx.AsyncClient(timeout=20) as client:r=await client.post(TOIR_URL+'/tickets',json=payload)
        if r.status_code!=201:raise ValueError('unexpected status')
        result=r.json()
        if result.get('status')!='created' or not isinstance(result.get('ticket_id'),str) or not result['ticket_id'].strip():raise ValueError('bad receipt')
    except (httpx.HTTPError,ValueError):
        with store.db() as c:c.execute("UPDATE drafts SET status='unknown' WHERE id=?",(draft_id,))
        raise HTTPException(502,'ТОиР не подтвердил создание. Результат отправки неизвестен; автоматический повтор отключён, чтобы не создать дубль.')
    with store.db() as c:c.execute("UPDATE drafts SET status='created',ticket_id=? WHERE id=?",(result['ticket_id'],draft_id))
    return {'kind':'ticket','ticket_id':result['ticket_id'],'payload':payload,'text':'Заявка зарегистрирована в Mock ТОиР.'}
