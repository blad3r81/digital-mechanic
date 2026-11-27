"""GigaChat native API bridge. Only the personal, explicitly free configuration."""
import asyncio
import json
import os
import re
import secrets
import ssl
import time
import uuid
from pathlib import Path

import httpx
from dotenv import dotenv_values


class GigaUnavailable(Exception):
    pass


class GigaChat:
    def __init__(self, transport=None):
        self.transport = transport
        self.lock = asyncio.Lock()
        self.token = None
        self.expires_at = 0
        self.last_usage = {}
        path = os.getenv('GIGACHAT_CREDENTIALS_FILE', '')
        saved = dotenv_values(path) if path and Path(path).is_file() else {}
        self.auth = os.getenv('GIGACHAT_AUTH_KEY') or saved.get('GIGACHAT_AUTH_KEY', '')
        self.ca_file = os.getenv('GIGACHAT_CA_FILE', '')
        self.proxy = os.getenv('GIGACHAT_PROXY', '')
        if self.proxy and not re.fullmatch(r'http://127\.0\.0\.1:[0-9]{1,5}',self.proxy):
            raise GigaUnavailable('Разрешён только локальный HTTP-прокси GigaChat.')

    @property
    def enabled(self):
        return bool(self.auth) and os.getenv('MODEL_FREE_ONLY_CONFIRMED') == 'true'

    @staticmethod
    def native_messages(messages):
        converted = []
        for message in messages:
            role = message['role']
            item = {'role': 'function' if role == 'tool' else role,
                    'content': message.get('content') or ''}
            calls = message.get('tool_calls', [])
            if calls:
                if len(calls) != 1:
                    raise GigaUnavailable('GigaChat v1 допускает один инструмент на шаг.')
                call = calls[0]['function']
                item['function_call'] = {'name': call['name'],
                                         'arguments': json.loads(call['arguments'])}
            if message.get('functions_state_id'):
                item['functions_state_id'] = message['functions_state_id']
            converted.append(item)
        return converted

    @staticmethod
    def normalize(message):
        result = {'role': 'assistant', 'content': message.get('content') or ''}
        if message.get('functions_state_id'):
            result['functions_state_id'] = message['functions_state_id']
        call = message.get('function_call')
        if call:
            arguments = call.get('arguments', {})
            if not isinstance(arguments, dict):
                raise GigaUnavailable('Модель вернула недопустимые аргументы инструмента.')
            result['tool_calls'] = [{'id': 'call_' + secrets.token_hex(8), 'type': 'function',
                                    'function': {'name': call['name'], 'arguments': json.dumps(arguments, ensure_ascii=False)}}]
        return result

    async def _token(self, client):
        if self.token and self.expires_at > time.time() + 60:
            return self.token
        response = await client.post('https://ngw.devices.sberbank.ru:9443/api/v2/oauth',
            headers={'Authorization': 'Basic ' + self.auth, 'RqUID': str(uuid.uuid4())},
            data={'scope': 'GIGACHAT_API_PERS'})
        if response.status_code != 200:
            raise GigaUnavailable(f'Авторизация GigaChat недоступна (HTTP {response.status_code}).')
        body = response.json()
        self.token = body['access_token']
        self.expires_at = body['expires_at'] / 1000
        return self.token

    async def complete(self, messages, tools=None):
        if not self.enabled:
            raise GigaUnavailable('Бесплатное подключение GigaChat не настроено.')
        if os.getenv('MODEL_NAME', 'GigaChat-3-Ultra') != 'GigaChat-3-Ultra':
            raise GigaUnavailable('Разрешена только выбранная бесплатная GigaChat-3-Ultra.')
        # Personal freemium permits a single generation at a time, across all chats.
        async with self.lock:
            try:
                context = ssl.create_default_context()
                if self.ca_file:
                    context.load_verify_locations(cafile=self.ca_file)
                async with httpx.AsyncClient(verify=context, transport=self.transport,
                                             proxy=self.proxy or None, timeout=90, trust_env=False) as client:
                    token = await self._token(client)
                    payload = {'model': 'GigaChat-3-Ultra', 'messages': self.native_messages(messages),
                               'max_tokens': 1200, 'temperature': 0, 'stream': False}
                    if tools:
                        payload['functions'] = [tool['function'] for tool in tools]
                        payload['function_call'] = 'auto'
                    response = await client.post('https://api.giga.chat/v1/chat/completions',
                        headers={'Authorization': 'Bearer ' + token}, json=payload)
                if response.status_code == 401:
                    self.token = None
                if response.status_code in {402, 403, 429}:
                    raise GigaUnavailable('GigaChat отклонил запрос или бесплатная квота закончилась. Платное продолжение отключено.')
                if response.status_code != 200:
                    raise GigaUnavailable(f'GigaChat вернул HTTP {response.status_code}.')
                body = response.json()
                if body['choices'][0].get('finish_reason') == 'error':
                    raise GigaUnavailable('GigaChat не смог сформировать аргументы инструмента.')
                self.last_usage = body.get('usage', {})
                return self.normalize(body['choices'][0]['message'])
            except (httpx.HTTPError, OSError, KeyError, ValueError, TypeError):
                # No raw response bodies, request headers or credential values escape.
                raise GigaUnavailable('Нет защищённого соединения с GigaChat или получен некорректный ответ. Проверьте доступ к сервису.') from None
