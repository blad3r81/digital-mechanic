import asyncio
import json
import sqlite3
import httpx
import pytest
from app.proxyapi import ProxyAPI,ProxyUnavailable

@pytest.fixture
def configured(monkeypatch,tmp_path):
    monkeypatch.setenv('MODEL_API_KEY','synthetic-test-key')
    monkeypatch.delenv('MODEL_CREDENTIALS_FILE',raising=False)
    monkeypatch.setenv('MODEL_BASE_URL','https://api.proxyapi.ru/v1')
    monkeypatch.setenv('MODEL_NAME','anthropic/claude-haiku-5-5')
    monkeypatch.setenv('MODEL_PAID_BUDGET_RUB','1')
    monkeypatch.setenv('MODEL_BUDGET_DATABASE',str(tmp_path/'budget.sqlite'))

def test_real_tool_format_and_measured_spend(configured):
    def handle(request):
        assert str(request.url)=='https://api.proxyapi.ru/v1/chat/completions'
        payload=json.loads(request.content)
        assert payload['tools'][0]['function']['name']=='diagnose'
        assert payload['tool_choice']=='auto'
        return httpx.Response(200,json={'choices':[{'message':{'role':'assistant','tool_calls':[{'id':'test','type':'function','function':{'name':'diagnose','arguments':'{}'}}]}}],
            'usage':{'prompt_tokens':100,'completion_tokens':50}})
    client=ProxyAPI(httpx.MockTransport(handle))
    result=asyncio.run(client.complete([{'role':'user','content':'test'}],[{'type':'function','function':{'name':'diagnose'}}]))
    assert result['tool_calls'][0]['function']['name']=='diagnose'
    with sqlite3.connect(client.db_path) as db:assert db.execute('SELECT micro_rub,status FROM spend').fetchone()==(10500,'measured')

def test_budget_blocks_before_any_network_request(configured):
    def forbidden(request):raise AssertionError('Budget must stop request before network')
    client=ProxyAPI(httpx.MockTransport(forbidden))
    _,reserved=client.reserve({'messages':[],'max_tokens':1200})
    with sqlite3.connect(client.db_path) as db:db.execute('UPDATE spend SET micro_rub=999999')
    with pytest.raises(ProxyUnavailable,match='бюджет'):asyncio.run(client.complete([]))

@pytest.mark.parametrize('status',[401,402,403,429])
def test_rejection_is_not_retried_and_hides_key(configured,status):
    calls=[]
    def handle(request):calls.append(request);return httpx.Response(status,json={'message':'synthetic-test-key'})
    client=ProxyAPI(httpx.MockTransport(handle))
    with pytest.raises(ProxyUnavailable) as error:asyncio.run(client.complete([]))
    assert len(calls)==1 and 'synthetic-test-key' not in str(error.value)
    with sqlite3.connect(client.db_path) as db:assert db.execute('SELECT micro_rub,status FROM spend').fetchone()==(0,'rejected')

def test_timeout_keeps_reservation(configured):
    def handle(request):raise httpx.ReadTimeout('synthetic timeout')
    client=ProxyAPI(httpx.MockTransport(handle))
    with pytest.raises(ProxyUnavailable):asyncio.run(client.complete([]))
    with sqlite3.connect(client.db_path) as db:
        cost,status=db.execute('SELECT micro_rub,status FROM spend').fetchone()
    assert cost>0 and status=='reserved'

def test_unapproved_provider_or_model_is_disabled(configured,monkeypatch):
    monkeypatch.setenv('MODEL_BASE_URL','https://unapproved.example/v1')
    assert not ProxyAPI().enabled

def test_long_context_cannot_enter_a_more_expensive_tariff(configured):
    def forbidden(request):raise AssertionError('Long context must be rejected before any network or reservation')
    client=ProxyAPI(httpx.MockTransport(forbidden))
    with pytest.raises(ProxyUnavailable,match='Контекст слишком большой'):
        asyncio.run(client.complete([{'role':'user','content':'x'*90001}]))
    assert not client.db_path.exists()

def test_truncated_answer_is_not_reported_as_missing_documentation(configured):
    def handle(request):return httpx.Response(200,json={'choices':[{'finish_reason':'length','message':{'role':'assistant','content':None,'thinking_blocks':[{'signature':'synthetic-private-metadata'}]}}],
        'usage':{'prompt_tokens':100,'completion_tokens':1200}})
    client=ProxyAPI(httpx.MockTransport(handle))
    with pytest.raises(ProxyUnavailable,match='оборвался') as error:asyncio.run(client.complete([]))
    assert 'synthetic-private-metadata' not in str(error.value)

