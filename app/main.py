import asyncio
import json
import os
import re
import secrets
import time
from contextlib import asynccontextmanager
from urllib.parse import urlparse
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from . import store, tools, agent
from .config import ROOT, MANUALS, MANUALS_DIR
from .model import ModelUnavailable

async def sweeper():
    while True:
        await asyncio.sleep(3600)
        store.cleanup()

@asynccontextmanager
async def lifespan(app):
    store.init()
    task=asyncio.create_task(sweeper())
    yield
    task.cancel()

app=FastAPI(title='Цифровой механик',lifespan=lifespan)
LOCKS={}

@app.middleware('http')
async def identity(request:Request,call_next):
    if request.method in {'POST','DELETE','PUT','PATCH'}:
        origin=request.headers.get('origin')
        if origin and urlparse(origin).netloc!=request.headers.get('host'):
            return JSONResponse({'detail':'Запрос с другого сайта отклонён.'},403)
        length=request.headers.get('content-length','0')
        if length.isdigit() and int(length)>16000:return JSONResponse({'detail':'Запрос слишком большой.'},413)
    token=request.cookies.get('mechanic_user','')
    fresh=not re.fullmatch(r'[A-Za-z0-9_-]{40,60}',token)
    if fresh:token=secrets.token_urlsafe(32)
    request.state.owner=store.owner_hash(token)
    response=await call_next(request)
    if fresh:response.set_cookie('mechanic_user',token,max_age=30*86400,httponly=True,samesite='strict',secure=os.getenv('COOKIE_SECURE')=='true')
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['Referrer-Policy']='same-origin'
    response.headers['Cache-Control']='no-store'
    response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; style-src 'self'; img-src 'self' blob: data:; connect-src 'self' blob:; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    if request.url.path=='/static/voice/vosk-worker-0.0.8.js':
        # Emscripten embind generates functions. Permit it only inside this
        # pinned dedicated worker; the document keeps its stricter policy.
        response.headers['Content-Security-Policy']="default-src 'none'; script-src 'self' 'unsafe-eval' 'wasm-unsafe-eval'; connect-src 'self' blob:; worker-src 'none'"
    return response

def chat_for(request,chat_id):
    c=store.get(request.state.owner,chat_id)
    if not c:raise HTTPException(404,'Диалог не найден или срок хранения истёк.')
    return c

class NewChat(BaseModel):
    vehicle_id:str=Field(min_length=1,max_length=40)
    session_id:str=Field(min_length=1,max_length=40)

class Action(BaseModel):
    action:str=Field(max_length=30)
    text:str=Field(default='',max_length=2000)
    chunk_ids:list[int]=Field(default_factory=list,max_length=10)
    draft_id:str=Field(default='',max_length=100)

@app.get('/api/health')
def health():return {'status':'ok','model_configured':agent.MODEL.enabled,'model_provider':agent.MODEL.provider,'model_name':agent.MODEL.name,'manuals_indexed':len({r['manual_id'] for r in tools.SEARCH.rows}),'synthetic':True}

@app.get('/api/vehicles')
def vehicles():
    return [{**{k:v[k] for k in ['vehicle_id','garage_no','make','model','engine_model']},'sessions':[{k:s[k] for k in ['session_id','checked_at','status','anomaly_score']} for s in v['sessions']]} for v in tools.VEHICLES.values()]

@app.get('/api/manuals')
def manuals():
    import pymupdf
    out=[]
    for m in MANUALS:
        path=MANUALS_DIR/m['file']
        if path.exists():
            with pymupdf.open(path) as pdf:out.append({**m,'pages':len(pdf)})
    return out

@app.get('/api/chats')
def chats(request:Request):return store.list_chats(request.state.owner)

@app.post('/api/chats',status_code=201)
def new_chat(req:NewChat,request:Request):
    tools.vehicle_pair(req.vehicle_id,req.session_id)
    if len(store.list_chats(request.state.owner))>=100:raise HTTPException(429,'Лимит 100 диалогов. Удалите ненужный диалог.')
    chat_id=store.create(request.state.owner,req.vehicle_id,req.session_id)
    return store.get(request.state.owner,chat_id)

@app.get('/api/chats/{chat_id}')
def get_chat(chat_id:str,request:Request):return chat_for(request,chat_id)

@app.delete('/api/chats/{chat_id}')
def delete_chat(chat_id:str,request:Request):
    chat_for(request,chat_id)
    with store.db() as c:c.execute('DELETE FROM chats WHERE id=? AND owner=?',(chat_id,request.state.owner))
    LOCKS.pop(chat_id,None)
    return {'deleted':True}

@app.post('/api/chats/{chat_id}/actions')
async def action(chat_id:str,req:Action,request:Request):
    chat=chat_for(request,chat_id)
    lock=LOCKS.setdefault(chat_id,asyncio.Lock())
    if lock.locked():raise HTTPException(409,'Дождитесь завершения текущего действия.')
    async with lock:
        chat=chat_for(request,chat_id)
        user_text=req.text or {'diagnose':'Получить результат диагностики','draft':'Подготовить заявку','confirm':'Подтвердить отправку заявки'}.get(req.action,req.action)
        store.message(chat_id,'user',{'kind':'text','text':user_text})
        try:
            if req.action=='diagnose':out=await tools.diagnose(chat)
            elif req.action=='search':
                if not req.text.strip():raise HTTPException(422,'Введите вопрос для поиска.')
                out=tools.search_manuals(chat,req.text)
            elif req.action=='draft':out=tools.draft_ticket(chat,req.chunk_ids)
            elif req.action=='confirm':out=await tools.confirm_ticket(chat,req.draft_id)
            elif req.action=='chat':out=await agent.run(chat,req.text)
            else:raise HTTPException(422,'Неизвестное действие.')
        except ModelUnavailable as e:out={'kind':'unavailable','text':str(e)}
        store.message(chat_id,'assistant',out)
        return out

@app.get('/api/manuals/{manual_id}/pages/{page}')
def page_image(manual_id:str,page:int,chat_id:str,request:Request):
    chat=chat_for(request,chat_id)
    engine=tools.VEHICLES[chat['vehicle_id']]['engine_model']
    m=next((m for m in MANUALS if m['id']==manual_id and engine in m['engines']),None)
    if not m or not (MANUALS_DIR/m['file']).exists():raise HTTPException(404,'Руководство не найдено для этого двигателя.')
    import pymupdf
    with pymupdf.open(MANUALS_DIR/m['file']) as pdf:
        if not 1<=page<=len(pdf):raise HTTPException(404,'Страница не найдена.')
        image=pdf[page-1].get_pixmap(matrix=pymupdf.Matrix(1.5,1.5),alpha=False).tobytes('png')
    return Response(image,media_type='image/png')

@app.get('/')
def index():return FileResponse(ROOT/'app/static/index.html')

app.mount('/static',StaticFiles(directory=ROOT/'app/static'),name='static')
