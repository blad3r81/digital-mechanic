import asyncio
import json
import time

import httpx
import pytest

from app.gigachat import GigaChat, GigaUnavailable


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv('GIGACHAT_AUTH_KEY', 'synthetic-test-secret')
    monkeypatch.setenv('MODEL_FREE_ONLY_CONFIRMED', 'true')
    monkeypatch.setenv('MODEL_NAME', 'GigaChat-3-Ultra')
    monkeypatch.delenv('GIGACHAT_CA_FILE', raising=False)
    monkeypatch.delenv('GIGACHAT_PROXY', raising=False)


def test_native_function_round_trip_and_oauth_cache(configured):
    requests = []
    def handle(request):
        requests.append(request)
        if request.url.path.endswith('/oauth'):
            assert request.content == b'scope=GIGACHAT_API_PERS'
            return httpx.Response(200, json={'access_token':'test-access', 'expires_at':int((time.time()+1800)*1000)})
        payload=json.loads(request.content)
        assert payload['model']=='GigaChat-3-Ultra'
        assert payload['function_call']=='auto'
        assert payload['functions'][0]['name']=='diagnose'
        assert 'tools' not in payload
        if len(payload['messages'])==1:
            message={'content':'','functions_state_id':'synthetic-state','function_call':{'name':'diagnose','arguments':{}}}
        else:
            assert payload['messages'][-2]['functions_state_id']=='synthetic-state'
            assert payload['messages'][-2]['function_call']=={'name':'diagnose','arguments':{}}
            assert payload['messages'][-1]['role']=='function'
            assert 'tool_call_id' not in payload['messages'][-1]
            message={'content':'{"insufficient":true,"evidence":[]}'}
        return httpx.Response(200,json={'choices':[{'message':message}],'usage':{'total_tokens':50}})
    async def scenario():
        client=GigaChat(httpx.MockTransport(handle))
        tools=[{'type':'function','function':{'name':'diagnose','parameters':{'type':'object','properties':{}}}}]
        messages=[{'role':'user','content':'Получить диагностику'}]
        first=await client.complete(messages,tools)
        assert first['tool_calls'][0]['function']['name']=='diagnose'
        messages.extend([first,{'role':'tool','tool_call_id':first['tool_calls'][0]['id'],'content':'{"status":"check_failed"}'}])
        final=await client.complete(messages,tools)
        assert json.loads(final['content'])['insufficient'] is True
        assert client.last_usage=={'total_tokens':50}
    asyncio.run(scenario())
    assert sum(r.url.path.endswith('/oauth') for r in requests)==1


def test_unconfirmed_account_never_makes_request(configured,monkeypatch):
    monkeypatch.setenv('MODEL_FREE_ONLY_CONFIRMED','false')
    def forbidden(request):raise AssertionError('Network request must not happen')
    with pytest.raises(GigaUnavailable,match='не настроено'):
        asyncio.run(GigaChat(httpx.MockTransport(forbidden)).complete([]))


@pytest.mark.parametrize('status',[401,402,403,429,503])
def test_failures_do_not_retry_or_expose_secrets(configured,status):
    calls=[]
    def handle(request):
        calls.append(request)
        if request.url.path.endswith('/oauth'):
            return httpx.Response(200,json={'access_token':'test-access','expires_at':int((time.time()+1800)*1000)})
        return httpx.Response(status,json={'message':'synthetic-test-secret test-access'})
    client=GigaChat(httpx.MockTransport(handle))
    with pytest.raises(GigaUnavailable) as error:asyncio.run(client.complete([{'role':'user','content':'test'}]))
    assert 'synthetic-test-secret' not in str(error.value)
    assert 'test-access' not in str(error.value)
    assert len(calls)==2
    if status==401:assert client.token is None


def test_paid_model_cannot_be_selected(configured,monkeypatch):
    monkeypatch.setenv('MODEL_NAME','paid-other-model')
    with pytest.raises(GigaUnavailable,match='Разрешена только'):
        asyncio.run(GigaChat().complete([]))
