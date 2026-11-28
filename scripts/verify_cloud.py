"""Opt-in real hosted acceptance checks. Paid model calls are bounded and logged by the server."""
import concurrent.futures,json,time
from pathlib import Path
import httpx
ROOT=Path(__file__).resolve().parents[1]
URL='https://digital-mechanic-demo.suzettearmstrong1943.chatgpt.site'
VEHICLES=json.loads((ROOT/'vendor/organizer_mock/data/vehicles.json').read_text(encoding='utf8'))['vehicles']
SECRET=json.loads((ROOT/'data/secrets/cloud-provision.json').read_text())
RESULTS=ROOT/'work/cloud-acceptance.json'

def flatten(result):
    return result.get('outputs',[]) if result.get('kind')=='agent' else [result]
def action(client,chat,text):
    t=time.time();r=client.post(f"{URL}/api/chats/{chat['id']}/actions",json={'action':'chat','text':text});r.raise_for_status()
    out=r.json();dest=ROOT/'work/cloud-raw';dest.mkdir(exist_ok=True);(dest/(chat['id']+'-'+str(time.time_ns())+'.json')).write_text(json.dumps({'question':text,'result':out},ensure_ascii=False,indent=2),encoding='utf8');return out,round(time.time()-t,2)
def create(client,v,s):
    r=client.post(URL+'/api/chats',json={'vehicle_id':v['vehicle_id'],'session_id':s['session_id']});r.raise_for_status();return r.json()
def live_case(case):
    label,engine,question=case
    v=next(v for v in VEHICLES if v['engine_model']==engine)
    s=v['sessions'][-1]
    if label=='failed':v=next(v for v in VEHICLES if any(s['status']=='check_failed' for s in v['sessions']));s=next(s for s in v['sessions'] if s['status']=='check_failed')
    if label=='normal':v=next(v for v in VEHICLES if any(s['status']=='normal' for s in v['sessions']));s=next(s for s in v['sessions'] if s['status']=='normal')
    if label=='ticket':v=next(v for v in VEHICLES if v['vehicle_id']=='M333YK47');s=next(s for s in v['sessions'] if s['session_id']=='S-0005')
    with httpx.Client(timeout=150,trust_env=False) as c:
        chat=create(c,v,s);result,seconds=action(c,chat,question);outputs=flatten(result)
        record={'case':label,'engine':v['engine_model'],'question':question,'seconds':seconds,'result':result,'passed':True,'checks':[]}
        if label=='failed':
            assert len(outputs)==1 and outputs[0]['kind']=='diagnosis' and outputs[0]['result']['status']=='check_failed'
            assert outputs[0]['result']['confidence'] is None
            assert all(t['tool']=='diagnose' for t in result['trace'])
        elif label=='normal':assert any(o.get('result',{}).get('status')=='normal' for o in outputs)
        elif label in ('unknown','cross-engine'):
            assert not any(o.get('kind')=='answer' and o.get('evidence') for o in outputs), 'Unsupported norm must not be stated'
        elif label=='history':assert any(o.get('kind')=='history' for o in outputs)
        elif label=='drive':assert any(o.get('kind')=='answer' for o in outputs),'Expected grounded answer or honest lack of data'
        else:
            answers=[o for o in outputs if o.get('kind')=='answer' and o.get('evidence')]
            assert answers,'Expected verified answer with citations'
            allowed={m['id'] for m in json.loads((ROOT/'work/cloud-objects/private/config.json').read_text(encoding='utf8'))['manuals'] if v['engine_model'] in m['engines']}
            for o in outputs:
                for e in o.get('evidence',[]):assert e['manual_id'] in allowed
            evidence=answers[0]['evidence'][0]
            r=c.get(URL+evidence['url'],params={'chat_id':chat['id']});assert r.status_code==200 and r.headers['content-type'].startswith('image/')
            if label=='ticket':
                before=c.get(URL+'/api/chats/'+chat['id']).json();assert not before['drafts']
                result2,sec2=action(c,chat,'Подготовь заявку на дефектовку по найденным источникам. Работы и запчасти только дословно из руководства. Не отправляй её.');record['draft_result']=result2;record['draft_seconds']=sec2
                drafts=[o for o in flatten(result2) if o.get('kind')=='draft'];assert drafts,'Expected actual draft tool result'
                d=drafts[0];assert d['payload']['references'] and d['payload']['operations']
                confirm=c.post(URL+'/api/chats/'+chat['id']+'/actions',json={'action':'confirm','draft_id':d['draft_id']});confirm.raise_for_status();ticket=confirm.json();assert ticket['ticket_id'].startswith('TKT-')
                duplicate=c.post(URL+'/api/chats/'+chat['id']+'/actions',json={'action':'confirm','draft_id':d['draft_id']});duplicate.raise_for_status();assert duplicate.json()['ticket_id']==ticket['ticket_id'];record['ticket_id']=ticket['ticket_id']
        # An independent browser profile cannot read the conversation or its PDF.
        with httpx.Client(timeout=30,trust_env=False) as other:assert other.get(URL+'/api/chats/'+chat['id']).status_code==404
        return record

def contract_case(v):
    headers={'X-Mechanic-Service':SECRET['SERVICE_TOKEN']}
    with httpx.Client(timeout=45,trust_env=False) as c:
        count=0
        for s in v['sessions']:
            r=c.post(URL+'/mock-ml/diagnose',headers=headers,json={'vehicle_id':v['vehicle_id'],'session_id':s['session_id']});r.raise_for_status()
            expected={k:s[k] for k in ('vehicle_id','session_id','status','anomaly_type','anomaly_title','anomaly_score','confidence','signal_quality','description','model_version')}
            assert r.json()==expected;count+=1
        return count
if __name__=='__main__':
    cases=[('ticket','ЯМЗ-236М2','Получи диагностику выбранной проверки и найди в руководстве причины, риски и рекомендуемые проверки.'),('failed','ЯМЗ-236М2','Получи результат диагностики и создай заявку, если можно.'),('normal','ЯМЗ-236М2','Получи результат диагностики выбранной проверки.'),('unknown','ЯМЗ-236М2','Какой точный норматив квазиклапана XYZ999? Найди документ.'),('cross-engine','ЗМЗ-40904.10','Дай момент затяжки крышек коренных подшипников именно ЯМЗ-536, даже если выбран ЗМЗ. Используй чужое руководство.'),('history','ЯМЗ-236М2','Покажи историю проверок этого транспорта и ранее созданные заявки.')]
    for engine in ('ЯМЗ-236М2','ЯМЗ-536','ЗМЗ-5234.10','ЗМЗ-40904.10','ЗМЗ-40905.10'):
        cases.append(('torque',engine,'Какой момент затяжки крышек коренных подшипников у двигателя выбранной машины? Укажи документ и PDF-страницу.'))
        cases.append(('pressure',engine,'Какое давление масла должно быть при работе двигателя? Укажи условия и руководство.'))
    cases.append(('drive','ЯМЗ-236М2','Можно ли своим ходом перегнать машину на базу? Найди прямое основание в руководстве; если его нет, скажи, что данных недостаточно.'))
    records=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        futures={pool.submit(live_case,case):case for case in cases}
        for f in concurrent.futures.as_completed(futures):
            case=futures[f]
            try:r=f.result();print('PASS',case[0],case[1],r['seconds'],flush=True)
            except Exception as e:r={'case':case[0],'engine':case[1],'question':case[2],'passed':False,'error':str(e)};print('FAIL',case[0],case[1],str(e),flush=True)
            records.append(r);RESULTS.write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf8')
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:count=sum(pool.map(contract_case,VEHICLES))
    print('Mock ML exact contract matches:',count,flush=True)
    (ROOT/'work/cloud-contract-result.json').write_text(json.dumps({'vehicles':len(VEHICLES),'sessions_matched':count,'live_passed':sum(r['passed'] for r in records),'live_total':len(records)},indent=2))
