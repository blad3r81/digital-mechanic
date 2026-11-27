"""Page-bound lexical RAG. No remote embedding service, no mixed-engine context."""
import collections
import hashlib
import json
import math
import re
import sqlite3
from .config import DATA, MANUALS, MANUALS_DIR

INDEX = DATA / 'manuals.sqlite'
STOP = set('какой какая какие как что это при для или по на из от до со не его если можно почему чем нужно сколько двигатель двигателя двигателе руководство ремонт проверки проверить'.split())
ALIASES = {'затяж':'затяж момент затяг','клапан':'клапан зазор','масл':'масл давлен смаз','топлив':'топлив форсунк насос','вкладыш':'вкладыш подшипник','коренн':'коренн подшипник','перегрев':'перегрев охлажд','грм':'газораспредел цепь натяж'}

def tokens(text):
    return [w[:6] for w in re.findall(r'[а-яёa-z0-9]+',text.lower().replace('ё','е')) if len(w)>2 and w not in STOP]

def build():
    import pymupdf
    conn=sqlite3.connect(INDEX)
    conn.executescript('DROP TABLE IF EXISTS chunks; DROP TABLE IF EXISTS manuals; CREATE TABLE manuals(id TEXT PRIMARY KEY,title TEXT,file TEXT,pages INTEGER,sha256 TEXT); CREATE TABLE chunks(id INTEGER PRIMARY KEY,manual_id TEXT,page INTEGER,text TEXT,terms TEXT); CREATE INDEX chunk_manual ON chunks(manual_id);')
    report=[]
    for m in MANUALS:
        path=MANUALS_DIR/m['file']
        if not path.exists():
            report.append({'manual':m['id'],'error':'missing'});continue
        pdf=pymupdf.open(path)
        conn.execute('INSERT INTO manuals VALUES (?,?,?,?,?)',(m['id'],m['title'],m['file'],len(pdf),hashlib.sha256(path.read_bytes()).hexdigest()))
        low=[]; count=0
        for idx,page in enumerate(pdf):
            text=page.get_text(sort=True).replace('\x00','')
            if len(text.strip())<50: low.append(idx+1)
            # Chunk within one PDF page; preserve verbatim text and units.
            paragraphs=text.split('\n\n')
            if len(paragraphs)<2: paragraphs=text.splitlines(keepends=True)
            chunk=''
            for para in paragraphs:
                if len(chunk)+len(para)>1900 and chunk:
                    conn.execute('INSERT INTO chunks(manual_id,page,text,terms) VALUES (?,?,?,?)',(m['id'],idx+1,chunk,json.dumps(tokens(chunk))))
                    count+=1;chunk=chunk[-300:]+'\n'
                chunk+=para+'\n'
            if chunk.strip():
                conn.execute('INSERT INTO chunks(manual_id,page,text,terms) VALUES (?,?,?,?)',(m['id'],idx+1,chunk,json.dumps(tokens(chunk))));count+=1
        report.append({'manual':m['id'],'pages':len(pdf),'chunks':count,'low_text_pages':low})
    conn.commit();conn.close()
    (DATA/'index-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return report

class Search:
    def __init__(self):
        self.rows=[];self.df=collections.Counter()
        if not INDEX.exists():return
        with sqlite3.connect(INDEX) as c:
            c.row_factory=sqlite3.Row
            for row in c.execute('SELECT c.*,m.title FROM chunks c JOIN manuals m ON c.manual_id=m.id'):
                r=dict(row);r['terms']=collections.Counter(json.loads(r['terms']));self.rows.append(r)
                self.df.update(r['terms'].keys())
        self.avg=sum(sum(r['terms'].values()) for r in self.rows)/max(1,len(self.rows))

    def search(self,engine,query,limit=5):
        allowed={m['id'] for m in MANUALS if engine in m['engines']}
        original=set(tokens(query))
        if not original:return []
        expanded=set(original)
        for k,v in ALIASES.items():
            if k in query.lower():expanded.update(tokens(v))
        ranked=[];n=max(1,len(self.rows))
        for r in self.rows:
            if r['manual_id'] not in allowed:continue
            matched=original.intersection(r['terms'])
            if len(matched)<min(2,len(original)):continue
            score=0;dl=sum(r['terms'].values())
            for term in expanded:
                tf=r['terms'][term]
                if tf: score+=math.log(1+(n-self.df[term]+.5)/(self.df[term]+.5))*tf*2.2/(tf+1.2*(.25+.75*dl/self.avg))
            score*=len(matched)/len(original)
            if score>1.5:ranked.append((score,r))
        ranked.sort(key=lambda v:v[0],reverse=True)
        out=[];seen=set()
        for score,r in ranked:
            key=(r['manual_id'],r['page'])
            if key in seen:continue
            seen.add(key)
            out.append({'chunk_id':r['id'],'manual_id':r['manual_id'],'manual':r['title'],'pdf_page':r['page'],'quote':r['text'].strip(),'score':round(score,3),'url':f"/api/manuals/{r['manual_id']}/pages/{r['page']}"})
            if len(out)>=limit:break
        return out

if __name__=='__main__':print(json.dumps(build(),ensure_ascii=False,indent=2))
