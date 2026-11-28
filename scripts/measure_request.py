"""Measure one complete demo question, including every paid tool-selection step."""
from pathlib import Path
import json,time
import httpx
ROOT=Path(__file__).resolve().parents[1];URL='https://digital-mechanic-demo.suzettearmstrong1943.chatgpt.site'
secret=json.loads((ROOT/'data/secrets/cloud-provision.json').read_text())
def usage(c):
    r=c.get(URL+'/__provision/usage',headers={'Authorization':'Bearer '+secret['PROVISION_TOKEN']});r.raise_for_status();return r.json()
with httpx.Client(timeout=150,trust_env=False) as c:
    before={r['id'] for r in usage(c)}
    r=c.post(URL+'/api/chats',json={'vehicle_id':'M333YK47','session_id':'S-0005'});r.raise_for_status();chat=r.json()
    t=time.time();r=c.post(URL+'/api/chats/'+chat['id']+'/actions',json={'action':'chat','text':'Получи результат диагностики выбранной проверки. Объясни предполагаемое отклонение, причины, риски и проверки по руководству.'});r.raise_for_status();result=r.json()
    steps=sorted([r for r in usage(c) if r['id'] not in before],key=lambda r:r['created'])
    if not steps or any(s['status']!='measured' or s['prompt_tokens'] is None for s in steps):raise RuntimeError('Full usage measurement unavailable')
    record={'measured_at':time.strftime('%Y-%m-%dT%H:%M:%S'),'model':'anthropic/claude-haiku-5-5','vehicle_id':'M333YK47','session_id':'S-0005','seconds':round(time.time()-t,2),'steps':steps,'gross_rub':sum(s['micro_rub'] for s in steps)/1e6,'net_rub':sum(s['micro_rub'] for s in steps)/1.05e6,'rate_input_gross':30,'rate_output_gross':150,'vat':.05,'tariff_source':'https://www.proxyapi.ru/models/anthropic/claude-haiku-5-5','result':result}
    (ROOT/'work/request-cost-measured.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({k:v for k,v in record.items() if k!='result'},ensure_ascii=False))
