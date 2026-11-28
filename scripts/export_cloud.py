"""Export private corpus, public assets and immutable model prompt separately from source."""
from pathlib import Path
import json,sqlite3,shutil,hashlib,re
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.config import DATA,ROOT,MANUALS,MANUALS_DIR
from app.agent import SYSTEM,DEFINITIONS

DEST=ROOT/'work/cloud-objects'
DEST.mkdir(parents=True,exist_ok=True)
def put(name,value):
    p=DEST/name;p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(value,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
with sqlite3.connect(DATA/'manuals.sqlite') as c:page_counts=dict(c.execute('SELECT id,pages FROM manuals'))
put('private/config.json',{'manuals':[{**m,'pages':page_counts[m['id']]} for m in MANUALS],'system':SYSTEM,'definitions':DEFINITIONS})
put('private/vehicles.json',json.loads((ROOT/'vendor/organizer_mock/data/vehicles.json').read_text(encoding='utf-8')))
with sqlite3.connect(DATA/'manuals.sqlite') as c:
    c.row_factory=sqlite3.Row
    rows=[dict(r) for r in c.execute('SELECT c.*,m.title FROM chunks c JOIN manuals m ON c.manual_id=m.id')]
    for r in rows:r['terms']=json.loads(r['terms'])
put('private/chunks.json',rows)
for p in (ROOT/'app/static').rglob('*'):
    if not p.is_file() or p.name.startswith('runtime-test') or p.name=='mobile-preview.html':continue
    dest=DEST/'public/static'/p.relative_to(ROOT/'app/static');dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dest)
dest=DEST/'public/index.html'
html=(ROOT/'app/static/index.html').read_text(encoding='utf-8')
def versioned(match):
    url=match.group(1);path=ROOT/'app'/url.lstrip('/')
    return '"'+url+'?v='+hashlib.sha256(path.read_bytes()).hexdigest()[:12]+'"' if path.is_file() else match.group(0)
html=re.sub(r'"(/static/[^"?]+)"',versioned,html)
dest.write_text(html,encoding='utf-8')
# Original PDF files never go into source control or a public static directory.
for m in MANUALS:
    target=DEST/'private/manuals'/m['id']/ 'original.pdf';target.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(MANUALS_DIR/m['file'],target)
print(json.dumps({'chunks':len(rows),'manuals':len(MANUALS),'objects':len(list(DEST.rglob('*')))},ensure_ascii=False))
