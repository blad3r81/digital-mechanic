"""Free-only provider routes and an explicit bounded paid route. No secret logging."""
import os
import time
import json
import secrets
import re
import httpx

class ModelUnavailable(Exception):
    pass

class Model:
    def __init__(self):
        self.provider=os.getenv('MODEL_PROVIDER','none')
        self.key=os.getenv('MODEL_API_KEY','')
        self.base=os.getenv('MODEL_BASE_URL','').rstrip('/')
        self.name=os.getenv('MODEL_NAME','')
        self.fallback=os.getenv('MODEL_FALLBACK','')
        self.cooldown=0
        self.giga=None
        self.proxyapi=None
        if self.provider=='proxyapi':
            from .proxyapi import ProxyAPI
            self.proxyapi=ProxyAPI()
        if self.provider=='gigachat':
            from .gigachat import GigaChat
            self.giga=GigaChat()

    @property
    def enabled(self):
        if self.provider=='proxyapi':return self.proxyapi.enabled
        if self.provider=='gigachat':return self.giga.enabled
        if self.provider=='ollama':return bool(self.base and self.name)
        return self.provider in {'alibaba','openrouter','cloudflare'} and bool(self.key and self.base and self.name)

    async def local_complete(self,messages,tools):
        # Only an already installed local model may be used; no pulls/cloud model routing.
        if not self.base.startswith(('http://127.0.0.1:','http://localhost:')) or ':cloud' in self.name:
            raise ModelUnavailable('Локальный адаптер допускает только установленную модель на этом компьютере.')
        try:
            async with httpx.AsyncClient(timeout=180,trust_env=False) as c:
                tags=await c.get(self.base+'/api/tags');tags.raise_for_status()
                if self.name not in {m['name'] for m in tags.json()['models']}:
                    raise ModelUnavailable('Локальная модель не установлена. Автоматическая загрузка отключена.')
                converted=[]
                for message in messages:
                    m=dict(message)
                    if 'tool_calls' in m:
                        m['tool_calls']=[{'function':{'name':t['function']['name'],'arguments':json.loads(t['function']['arguments'])}} for t in m['tool_calls']]
                    if m['role']=='tool':m.pop('tool_call_id',None)
                    converted.append(m)
                payload={'model':self.name,'messages':converted,'stream':False,'think':False,'keep_alive':'2m',
                         'options':{'temperature':0,'num_ctx':4096,'num_predict':1200}}
                if tools:payload['tools']=tools
                response=await c.post(self.base+'/api/chat',json=payload);response.raise_for_status()
            result=response.json()['message']
            if result.get('tool_calls'):
                result['tool_calls']=[{'id':'call_'+secrets.token_hex(8),'type':'function',
                                      'function':{'name':t['function']['name'],'arguments':json.dumps(t['function']['arguments'],ensure_ascii=False)}} for t in result['tool_calls']]
            return result
        except (httpx.HTTPError,KeyError,ValueError):
            raise ModelUnavailable('Локальная Qwen не ответила. Проверьте процесс модели и доступную память.')

    async def validate_free(self,name):
        if self.provider=='cloudflare':
            if os.getenv('MODEL_FREE_ONLY_CONFIRMED')!='true':
                raise ModelUnavailable('Сначала проверьте Workers Free в аккаунте Cloudflare.')
            if not re.fullmatch(r'https://api\.cloudflare\.com/client/v4/accounts/[a-f0-9]{32}/ai/v1',self.base) or name!='@cf/qwen/qwen3.8-27b':
                raise ModelUnavailable('Неверный endpoint или непроверенная модель Cloudflare.')
        elif self.provider=='alibaba':
            if os.getenv('MODEL_FREE_ONLY_CONFIRMED')!='true':
                raise ModelUnavailable('Сначала подтвердите Free Quota Only в настройках сервиса.')
            if not self.base.startswith('https://') or not any(self.base.split('/')[2].endswith(s) for s in ('.aliyuncs.com','.alibabacloud.com')):
                raise ModelUnavailable('Неверный адрес официального Alibaba API.')
        elif self.provider=='openrouter':
            if self.base!='https://openrouter.ai/api/v1' or not name.endswith(':free'):
                raise ModelUnavailable('Разрешены только бесплатные модели OpenRouter.')
            async with httpx.AsyncClient(timeout=15) as c:
                r=await c.get(self.base+'/models');r.raise_for_status()
            m=next((m for m in r.json()['data'] if m['id']==name),None)
            if not m or 'tools' not in m.get('supported_parameters',[]) or any(float(m.get('pricing',{}).get(k,1))!=0 for k in ['prompt','completion']):
                raise ModelUnavailable('Бесплатная модель с инструментами сейчас недоступна.')
        else:raise ModelUnavailable('Модель не подключена.')

    async def complete(self,messages,tools=None,response_format=None):
        if not self.enabled:raise ModelUnavailable('Облачная модель не подключена. Доступны диагностика, поиск и заявки через кнопки.')
        if self.provider=='proxyapi':
            from .proxyapi import ProxyUnavailable
            try:return await self.proxyapi.complete(messages,tools,response_format=response_format)
            except ProxyUnavailable as error:raise ModelUnavailable(str(error)) from None
        if self.provider=='gigachat':
            from .gigachat import GigaUnavailable
            try:return await self.giga.complete(messages,tools)
            except GigaUnavailable as error:raise ModelUnavailable(str(error)) from None
        if self.provider=='ollama':return await self.local_complete(messages,tools)
        if time.time()<self.cooldown:raise ModelUnavailable('Бесплатный API временно недоступен. Повторите позже; платное продолжение отключено.')
        names=list(dict.fromkeys(n for n in [self.name,self.fallback] if n))
        for i,name in enumerate(names):
            try:
                await self.validate_free(name)
                payload={'model':name,'messages':messages,'max_tokens':1200,'temperature':0.1}
                if self.provider=='cloudflare':
                    payload.pop('max_tokens')
                    payload['max_completion_tokens']=1200
                    payload['reasoning_effort']='low'
                if tools:payload['tools']=tools;payload['tool_choice']='auto'
                if self.provider=='openrouter':payload['provider']={'require_parameters':True,'max_price':{'prompt':0,'completion':0}}
                async with httpx.AsyncClient(timeout=60) as c:
                    r=await c.post(self.base+'/chat/completions',headers={'Authorization':'Bearer '+self.key},json=payload)
                if r.status_code in {402,403,404,429,503}:
                    if i+1<len(names):continue
                    self.cooldown=time.time()+60
                    raise ModelUnavailable('Лимит бесплатного API или модель недоступна. Используйте кнопки диагностики и поиска; платные вызовы не выполняются.')
                if r.status_code!=200:raise ModelUnavailable(f'API модели вернул HTTP {r.status_code}.')
                return r.json()['choices'][0]['message']
            except (httpx.HTTPError,KeyError,ValueError):
                if i+1==len(names):raise ModelUnavailable('Не удалось получить ответ модели. Попробуйте позже.')
        raise ModelUnavailable('Бесплатная модель недоступна.')
