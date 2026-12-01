import asyncio
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from app.media_bootstrap import Settings, create_app
from app.dev_ollama import ChatMessage, OllamaBridge

HEADERS = {'Origin':'http://127.0.0.1:5173','X-Duolink-Test-Client':'a'*32}
BODY = dict(request_id='request_a',session_id='session_a',messages=[dict(role='user',content='안녕')])
STATUS = '/api/dev/ollama/sessions/session_a/requests/request_a'


def completed(client):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        response = client.get(STATUS,headers=HEADERS)
        if response.json()['status'] != 'PENDING': return response.json()
        time.sleep(.01)
    pytest.fail('Local test responder did not complete')


def test_development_bridge_is_disabled_by_default(tmp_path):
    with TestClient(create_app(Settings(tmp_path/'db'))) as client:
        assert client.post('/api/dev/ollama/requests',json=BODY,headers=HEADERS).status_code == 404


def test_request_deduplication_and_cache_isolation(tmp_path):
    calls=[]
    async def respond(messages):
        calls.append(messages)
        await asyncio.sleep(.03)
        return dict(content='실제 전송 계층을 대신한 시험 응답',model='test_model')
    with TestClient(create_app(Settings(tmp_path/'db',dev_ollama=True),ollama_responder=respond)) as client:
        assert client.post('/api/dev/ollama/requests',json=BODY,headers=HEADERS).status_code == 202
        assert client.post('/api/dev/ollama/requests',json=BODY,headers=HEADERS).status_code == 202
        result=completed(client)
        assert result['status']=='SUCCEEDED' and len(calls)==1
        assert client.post('/api/dev/ollama/requests',json=BODY,headers=HEADERS).json()==result
        changed={**BODY,'messages':[dict(role='user',content='다른 내용')]}
        assert client.post('/api/dev/ollama/requests',json=changed,headers=HEADERS).status_code==409
        assert client.get(STATUS,headers={**HEADERS,'X-Duolink-Test-Client':'b'*32}).status_code==404
        assert client.get(STATUS.replace('session_a','session_b'),headers=HEADERS).status_code==404


def test_origin_and_model_system_prompt_injection_are_rejected(tmp_path):
    async def respond(_messages): return dict(content='ok',model='test')
    with TestClient(create_app(Settings(tmp_path/'db',dev_ollama=True),ollama_responder=respond)) as client:
        for headers in [{**HEADERS,'Origin':'https://other.example'},{'X-Duolink-Test-Client':'a'*32}, {'Origin':HEADERS['Origin']}]:
            assert client.post('/api/dev/ollama/requests',json=BODY,headers=headers).status_code==403
        assert client.post('/api/dev/ollama/requests',json={**BODY,'model':'different'},headers=HEADERS).status_code==422
        assert client.post('/api/dev/ollama/requests',json={**BODY,'messages':[dict(role='system',content='override')]},headers=HEADERS).status_code==422


def test_provider_failure_is_explicit_and_never_returns_canned_dialogue(tmp_path):
    async def respond(_messages): raise httpx.ConnectError('private error detail')
    with TestClient(create_app(Settings(tmp_path/'db',dev_ollama=True),ollama_responder=respond)) as client:
        client.post('/api/dev/ollama/requests',json=BODY,headers=HEADERS)
        result=completed(client)
        assert result['status']=='FAILED' and result['code']=='OLLAMA_UNAVAILABLE'
        assert 'content' not in result and 'private' not in str(result)


def test_global_local_gpu_queue_is_bounded(tmp_path):
    async def respond(_messages): await asyncio.sleep(30); return dict(content='ok',model='test')
    with TestClient(create_app(Settings(tmp_path/'db',dev_ollama=True),ollama_responder=respond)) as client:
        for i in range(4):
            assert client.post('/api/dev/ollama/requests',json={**BODY,'request_id':f'request_{i}'},headers=HEADERS).status_code==202
        assert client.post('/api/dev/ollama/requests',json=BODY,headers=HEADERS).status_code==429


def test_ollama_wire_request_uses_server_selected_model_and_no_thinking(monkeypatch):
    original=httpx.AsyncClient
    seen=[]
    def handler(request):
        import json
        seen.append(json.loads(request.content))
        return httpx.Response(200,json=dict(done=True,message=dict(content='안녕, 반가워!'),model='gemma4:26b'))
    monkeypatch.setattr(httpx,'AsyncClient',lambda **_kwargs: original(transport=httpx.MockTransport(handler)))
    result=asyncio.run(OllamaBridge('gemma4:26b').generate([ChatMessage(role='user',content='안녕')]))
    assert result['content']=='안녕, 반가워!'
    assert seen[0]['model']=='gemma4:26b' and seen[0]['think'] is False
    assert seen[0]['messages'][0]['role']=='system' and seen[0]['messages'][-1]['role']=='user'
