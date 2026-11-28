"""Upload private corpus and public assets via a short-lived protected seed endpoint."""
import concurrent.futures,hashlib,json,mimetypes,sqlite3,time
from pathlib import Path
import httpx
ROOT=Path(__file__).resolve().parents[1]
SECRETS=json.loads((ROOT/'data/secrets/cloud-provision.json').read_text())
URL='https://digital-mechanic-demo.suzettearmstrong1943.chatgpt.site'
HEADERS={'Authorization':'Bearer '+SECRETS['PROVISION_TOKEN'],'OAI-Sites-Authorization':'Bearer '+SECRETS.get('SITE_BYPASS','')}
OBJECTS=ROOT/'work/cloud-objects'
LEDGER=ROOT/'work/cloud-uploaded.json'
done=json.loads(LEDGER.read_text()) if LEDGER.exists() else {}
def put(p):
    key=p.relative_to(OBJECTS).as_posix();digest=hashlib.sha256(p.read_bytes()).hexdigest()
    if done.get(key)==digest:return key,digest,False
    for attempt in range(3):
        try:
            with httpx.Client(timeout=120,trust_env=False) as client:
                r=client.put(URL+'/__provision/object',params={'key':key},headers=HEADERS,content=p.read_bytes())
            if r.status_code!=200:raise RuntimeError(f'HTTP {r.status_code}: {r.text[:180]}')
            return key,digest,True
        except Exception:
            if attempt==2:raise
            time.sleep(1+attempt)
if __name__=='__main__':
    with httpx.Client(timeout=60,trust_env=False) as client:
        r=client.get(URL+'/__provision/status',headers=HEADERS);print('Provision HTTP',r.status_code,flush=True);r.raise_for_status()
        with sqlite3.connect(ROOT/'data/api-budget.sqlite') as db:used=db.execute('SELECT COALESCE(SUM(micro_rub),0) FROM spend').fetchone()[0]
        client.post(URL+'/__provision/budget',headers=HEADERS,json={'micro_rub':used}).raise_for_status()
    files=sorted((p for p in OBJECTS.rglob('*') if p.is_file()),key=lambda p:('pages' in p.parts,p.stat().st_size))
    count=0
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for key,digest,uploaded in pool.map(put,files):
            done[key]=digest;count+=1
            if count%50==0 or count==len(files):
                LEDGER.write_text(json.dumps(done));print(f'{count}/{len(files)} objects verified/uploaded',flush=True)
    LEDGER.write_text(json.dumps(done));print('Provision complete',flush=True)
