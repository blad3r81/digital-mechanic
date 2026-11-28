"""Explicit paid provider with durable conservative local spend reservations."""
import asyncio
import json
import math
import os
from pathlib import Path
import secrets
import sqlite3
import time
from decimal import Decimal,InvalidOperation,ROUND_CEILING

import httpx
from dotenv import dotenv_values

RATES={'anthropic/claude-haiku-5-5':(30,150)}  # RUB per million tokens; checked 2026-11-27.

class ProxyUnavailable(Exception):pass

class ProxyAPI:
    def __init__(self,transport=None):
        path=os.getenv('MODEL_CREDENTIALS_FILE','')
        saved=dotenv_values(path) if path and Path(path).is_file() else {}
        self.key=saved.get('MODEL_API_KEY') or os.getenv('MODEL_API_KEY','')
        self.name=os.getenv('MODEL_NAME','')
        self.base=os.getenv('MODEL_BASE_URL','').rstrip('/')
        self.limit=float(os.getenv('MODEL_PAID_BUDGET_RUB','0'))
        self.db_path=Path(os.getenv('MODEL_BUDGET_DATABASE',str(Path(__file__).resolve().parents[1]/'data/api-budget.sqlite')))
        self.transport=transport
        self.last_usage={}

    @property
    def enabled(self):return bool(self.key) and self.base=='https://api.proxyapi.ru/v1' and self.name in RATES and 0<self.limit<=400

    def reserve(self,payload):
        # UTF-8 byte count + protocol allowance intentionally overestimates input.
        # Unknown/failed requests keep their reservation, so retries cannot hide spend.
        incoming,outgoing=RATES[self.name]
        estimate=math.ceil((len(json.dumps(payload,ensure_ascii=False).encode())+4096)*incoming+payload['max_tokens']*outgoing)
        self.db_path.parent.mkdir(parents=True,exist_ok=True)
        with sqlite3.connect(self.db_path,timeout=15) as db:
            db.execute('CREATE TABLE IF NOT EXISTS spend(id TEXT PRIMARY KEY,micro_rub INTEGER NOT NULL,status TEXT NOT NULL,created REAL NOT NULL)')
            db.execute('BEGIN IMMEDIATE')
            used=db.execute('SELECT COALESCE(SUM(micro_rub),0) FROM spend').fetchone()[0]
            if used+estimate>int(self.limit*1_000_000):
                raise ProxyUnavailable('Достигнут установленный бюджет API. Автоматическое продолжение отключено.')
            request_id=secrets.token_hex(16)
            db.execute('INSERT INTO spend VALUES(?,?,?,?)',(request_id,estimate,'reserved',time.time()))
        return request_id,estimate

    def settle(self,request_id,usage,reserved):
        incoming,outgoing=RATES[self.name]
        if not isinstance(usage.get('prompt_tokens'),int) or not isinstance(usage.get('completion_tokens'),int):return
        cost=usage['prompt_tokens']*incoming+usage['completion_tokens']*outgoing
        billed=usage.get('cost_rub')
        if isinstance(billed,(int,float)) and math.isfinite(billed) and billed>=0:
            cost=int((Decimal(str(billed))*1_000_000).to_integral_value(rounding=ROUND_CEILING))
        if cost<0:return
        with sqlite3.connect(self.db_path,timeout=15) as db:
            db.execute('UPDATE spend SET micro_rub=?,status=? WHERE id=?',(max(0,cost),'measured',request_id))

    async def complete(self,messages,tools=None,response_format=None):
        if not self.enabled:raise ProxyUnavailable('ProxyAPI не настроен или не задан бюджет до 400 ₽.')
        payload={'model':self.name,'messages':messages,'max_tokens':4096,'reasoning_effort':'minimal','temperature':0}
        if tools:payload.update(tools=tools,tool_choice='auto')
        if response_format:payload['response_format']=response_format
        if len(json.dumps(payload,ensure_ascii=False).encode())>90000:
            raise ProxyUnavailable('Контекст слишком большой для выбранного тарифного предела. Начните новый разговор или сузьте вопрос. Запрос к модели не отправлен.')
        request_id,reserved=self.reserve(payload)
        try:
            async with httpx.AsyncClient(timeout=70,trust_env=False,transport=self.transport) as client:
                response=await client.post(self.base+'/chat/completions',headers={'Authorization':'Bearer '+self.key},json=payload)
            if response.status_code!=200:
                if response.status_code in {400,401,402,403,404,422,429}:
                    with sqlite3.connect(self.db_path) as db:db.execute('UPDATE spend SET micro_rub=0,status=? WHERE id=?',('rejected',request_id))
                if response.status_code==402:raise ProxyUnavailable('ProxyAPI отклонил запрос: недостаточно средств или исчерпан бюджет ключа. Пополнение автоматически не выполняется.')
                raise ProxyUnavailable(f'ProxyAPI вернул HTTP {response.status_code}. Проверьте доступ модели и настройки ключа.')
            body=response.json()
            self.last_usage=body.get('usage',{})
            self.settle(request_id,self.last_usage,reserved)
            message=body['choices'][0]['message']
            if not isinstance(message,dict):raise ValueError()
            finish=body['choices'][0].get('finish_reason')
            if finish=='length':raise ProxyUnavailable('Ответ модели оборвался по лимиту вывода. Сузьте вопрос; это не означает отсутствия сведений в руководстве.')
            return {k:message[k] for k in ('role','content','tool_calls') if k in message}
        except (httpx.HTTPError,ValueError,KeyError,TypeError):
            raise ProxyUnavailable('Не получен корректный ответ ProxyAPI. Автоматический повтор отключён; введённый вопрос сохранён.') from None
