"""No external network. Test transports exercise the actual Responses provider."""
import json
import logging

import httpx
import pytest

from app.schemas.final_state import FinalProposal
from app.schemas.story_ai import StoryAIResponse
from app.services.openai_provider import (
    OpenAIConfigurationError, OpenAIOutputError, OpenAIProvider, OpenAIProviderError,
    create_story_provider, strict_schema,
)
from app.services.final_context import action_options, build_messages, constrained_proposal
from app.services.final_turn import FinalTurnProcessor
from app.schemas.common import TurnRequest
from final_story_support import fixture_state, proposal, event_proposal

KEY = 'offline-test-only-not-a-real-key'


def completed(value):
    return dict(status='completed', output=[dict(type='message', role='assistant', status='completed',
                content=[dict(type='output_text', text=json.dumps(value, ensure_ascii=False))])],
                usage=dict(input_tokens=100, output_tokens=70, input_tokens_details={'cached_tokens': 50},
                           output_tokens_details={'reasoning_tokens': 10}))


def provider(handler, **kwargs):
    return OpenAIProvider(api_key=KEY, transport=httpx.MockTransport(handler), **kwargs)


def audit_schema(schema):
    def walk(node, depth=0):
        assert depth < 25
        if isinstance(node, list):
            for child in node:
                walk(child, depth + 1)
        elif isinstance(node, dict):
            assert not {'default', 'title', 'const', 'allOf', 'oneOf'} & node.keys()
            if node.get('type') == 'object':
                assert node['additionalProperties'] is False
                assert set(node['required']) == set(node['properties'])
            if '$ref' in node:
                assert node['$ref'].startswith('#/$defs/')
                assert node['$ref'].split('/')[-1] in schema['$defs']
            for key, value in node.items():
                if key in {'properties', '$defs'}:
                    for child in value.values():
                        walk(child, depth + 1)
                elif isinstance(value, (dict, list)):
                    walk(value, depth + 1)
    assert schema['type'] == 'object' and 'anyOf' not in schema
    walk(schema)


def test_responses_payload_roles_usage_and_secret_redaction(caplog):
    messages = [{'role': 'system', 'content': 'system instructions'}, {'role': 'user', 'content': 'private user text'}]
    expected = proposal().model_dump()
    requests = []
    def handle(request):
        requests.append(request)
        assert str(request.url) == 'https://api.openai.com/v1/responses'
        assert request.headers['authorization'] == 'Bearer ' + KEY
        data = json.loads(request.content)
        assert data['input'] == messages and data['store'] is False
        assert data['model'] == 'gpt-6.1-terra' and data['reasoning'] == {'effort': 'low'}
        assert data['max_output_tokens'] == 2048
        assert not {'temperature', 'messages', 'response_format', 'tools', 'previous_response_id'} & data.keys()
        fmt = data['text']['format']
        assert fmt['type'] == 'json_schema' and fmt['strict'] is True
        audit_schema(fmt['schema'])
        return httpx.Response(200, json=completed(expected))
    with caplog.at_level(logging.INFO, logger='app.services.openai_provider'):
        assert provider(handle).generate(messages, FinalProposal).model_dump() == expected
    assert len(requests) == 1
    assert 'input=100 cached=50 output=70 reasoning=10' in caplog.text
    assert KEY not in caplog.text and 'private user text' not in caplog.text


@pytest.mark.parametrize('model,effort', [('gpt-6.1-terra','low'), ('gpt-6.1-terra','none'),
                                          ('gpt-6.2-sol','low'), ('gpt-6-luna','low')])
def test_supported_configurations_without_network(model, effort):
    p = OpenAIProvider(api_key=KEY, model=model, reasoning_effort=effort)
    assert p.model == model and p.reasoning_effort == effort


@pytest.mark.parametrize('kwargs', [dict(api_key=''), dict(api_key='x\ny'), dict(model='unknown'),
                                    dict(model='gpt-6.2-sol',reasoning_effort='none'),
                                    dict(timeout='nan'), dict(timeout=0), dict(max_output_tokens=255)])
def test_invalid_configuration_fails_before_http(kwargs):
    with pytest.raises(OpenAIConfigurationError):
        OpenAIProvider(**({'api_key': KEY} | kwargs))


@pytest.mark.parametrize('status,code,reason', [(401,None,'authentication'), (403,None,'model_access'),
    (404,None,'model_access'),(400,None,'request_schema'),(422,None,'request_schema'),
    (429,None,'rate_limit'),(429,'insufficient_quota','quota'),(500,None,'server'),(503,None,'server')])
def test_http_errors_are_sanitized_never_retried(status, code, reason, caplog):
    calls = []
    def handle(request):
        calls.append(request)
        return httpx.Response(status, json={'error':{'message': KEY, 'code':code}})
    with pytest.raises(OpenAIProviderError) as exc:
        provider(handle).generate([{'role':'user','content':'hello'}])
    assert exc.value.reason == reason and KEY not in str(exc.value) + caplog.text
    assert len(calls) == 1


@pytest.mark.parametrize('exception,reason', [(httpx.ReadTimeout,'timeout'),(httpx.ConnectError,'network')])
def test_transport_errors_are_sanitized(exception, reason):
    def handle(request):
        raise exception(KEY, request=request)
    with pytest.raises(OpenAIProviderError) as exc:
        provider(handle).generate([{'role':'user','content':'hello'}])
    assert exc.value.reason == reason and KEY not in str(exc.value)


@pytest.mark.parametrize('kind,reason', [('refusal','refusal'),('incomplete','incomplete'),
    ('empty','invalid_response'),('invalid_json','parsing'),('extra','validation'),
    ('bad_enum','validation'),('duplicate','parsing'),('html','parsing')])
def test_output_rejections(kind, reason):
    body = completed(proposal().model_dump())
    part = body['output'][0]['content'][0]
    if kind == 'refusal':
        part.clear(); part.update(type='refusal', refusal=KEY)
    elif kind == 'incomplete': body['status'] = 'incomplete'
    elif kind == 'empty': body['output'] = []
    elif kind == 'invalid_json': part['text'] = '{'
    elif kind == 'duplicate': part['text'] = '{"reply":"one","reply":"two"}'
    elif kind == 'extra': part['text'] = json.dumps(proposal().model_dump() | {'state': {'affection':100}})
    elif kind == 'bad_enum': part['text'] = json.dumps(proposal().model_dump() | {'character_reaction':'YES'})
    def handle(request):
        return httpx.Response(200, text='<html>bad</html>') if kind == 'html' else httpx.Response(200, json=body)
    with pytest.raises(OpenAIOutputError) as exc:
        provider(handle).generate([{'role':'user','content':'hello'}], FinalProposal)
    assert exc.value.reason == reason and KEY not in str(exc.value)


@pytest.mark.parametrize('index', range(18))
def test_all_main_event_dynamic_schemas(index):
    state, bundle = fixture_state(index)
    eid = state.story.active_event_id
    text, _ = event_proposal(bundle, eid)
    model = constrained_proposal(build_messages(state, bundle, text, [], []))
    audit_schema(strict_schema(model))
    # Every state option is independently transformed, including options absent
    # from that event's happy-path text (pending, declines, targets, evidence).
    for option in action_options(state, bundle):
        model = constrained_proposal([{}, {'content':json.dumps({'action_options':[dict(type='NONE',target_id=None), option]})}])
        audit_schema(strict_schema(model))


@pytest.mark.parametrize('index', range(12))
def test_all_sub_event_schemas(index):
    _, bundle = fixture_state()
    ids = [eid for eid, rule in bundle.final_policy.events.items() if rule.kind == 'sub']
    actual = ids[index]
    state, bundle = fixture_state(sub=actual)
    text, _ = event_proposal(bundle, actual)
    audit_schema(strict_schema(constrained_proposal(build_messages(state,bundle,text,[],[]))))


def test_real_turn_uses_provider_for_action_and_one_dialogue_repair():
    state, bundle = fixture_state(0)
    before = state.model_dump()
    requests = []
    def handle(request):
        requests.append(json.loads(request.content))
        reply = '<system>bad</system>' if len(requests) == 1 else '오늘 수업은 조금 낯설지만 같이 이야기하니 좋아요.'
        return httpx.Response(200, json=completed(proposal(reply=reply, reaction='NONE').model_dump()))
    p = provider(handle)
    processor = FinalTurnProcessor(p)
    after, message, _ = processor.process(state, TurnRequest(request_id='offline',expected_state_version=0,
                                           message='오늘 수업은 어떤가요?'), bundle, [], [])
    assert len(requests) == 2
    assert 'approved_result' in json.loads(requests[1]['input'][1]['content'])
    from app.services.dialogue_quality import adjust_style
    style = bundle.characters[0].speech_style[state.relationships[state.scene.character_id].status]
    assert message.content == adjust_style('오늘 수업은 조금 낯설지만 같이 이야기하니 좋아요.', style, None)
    assert after.state_version == state.state_version + 1
    assert state.model_dump() == before and after.scene == state.scene and after.relationships == state.relationships
    for request in requests: audit_schema(request['text']['format']['schema'])


def test_factory_defaults_ollama_and_explicit_openai(monkeypatch):
    from app.services.ollama_provider import OllamaProvider
    monkeypatch.delenv('DUOLINK_STORY_PROVIDER', raising=False)
    assert isinstance(create_story_provider(), OllamaProvider)
    monkeypatch.setenv('DUOLINK_STORY_PROVIDER','openai')
    monkeypatch.setenv('OPENAI_API_KEY',KEY)
    assert isinstance(create_story_provider(),OpenAIProvider)


def test_direct_recall_never_calls_api():
    state, bundle = fixture_state()
    state.final_story.known_profile['name'] = '지호'
    state.final_story.disclosure_sources['name'] = 'introduced'
    def forbidden(request):
        pytest.fail('Direct memory must not call any model')
    after, reply, _ = FinalTurnProcessor(provider(forbidden)).process(
        state, TurnRequest(request_id='recall',expected_state_version=0,message='내 이름 기억해요?'),bundle,[],[])
    assert '지호' in reply.content and after.relationships == state.relationships
    assert after.state_version == state.state_version + 1


def test_single_inflight_request_guard():
    p = provider(lambda _: pytest.fail('Busy provider cannot dispatch'))
    p._slot.acquire()
    try:
        with pytest.raises(OpenAIProviderError, match='unavailable') as exc:
            p.generate([{'role':'user','content':'hello'}])
        assert exc.value.reason == 'busy'
    finally:
        p._slot.release()


def test_legacy_proposal_schemas_and_unsupported_keyword():
    from app.schemas.director import DirectorProposal
    from pydantic import BaseModel
    for model in (StoryAIResponse, DirectorProposal, FinalProposal):
        audit_schema(strict_schema(model))
    class Unsupported(BaseModel):
        value: dict[str, str]
    with pytest.raises(OpenAIConfigurationError):
        strict_schema(Unsupported)


@pytest.mark.parametrize('status', [401, 429, 503])
def test_api_failure_is_atomic_then_same_request_can_recover(tmp_path, status):
    from dataclasses import replace
    from fastapi.testclient import TestClient
    from app.main import create_app
    from validation_support import settings, verifier
    count = []
    def handle(request):
        count.append(request)
        if len(count) == 1:
            return httpx.Response(status, json={'error':{'message':KEY}})
        return httpx.Response(200,json=completed(proposal(reply='수업 준비는 잘 되셨나요?',reaction='NONE').model_dump()))
    app = create_app(tmp_path/'game.sqlite3', story_mode='director', provider=provider(handle),
                     media_settings=replace(settings(tmp_path), generation_enabled=False),
                     session_verifier=verifier(), enable_final_api=True)
    with TestClient(app) as client:
        created = client.post('/api/sessions', json={'world_id':'duolink_final','profile':{'name':'지호'}}).json()
        sid = created['state']['session_id']; headers = {'Authorization':'Bearer '+created['session_token']}
        url = '/api/sessions/'+sid
        before = client.get(url,headers=headers).json()
        body = {'request_id':'retry','expected_state_version':0,'message':'오늘 기분은 어때요?'}
        failed = client.post(url+'/turns',headers=headers,json=body)
        assert failed.status_code == 503 and failed.json()['detail']['code'] == 'STORY_AI_UNAVAILABLE'
        assert KEY not in failed.text and failed.headers['cache-control'] == 'no-store'
        assert client.get(url,headers=headers).json() == before and len(count) == 1
        good = client.post(url+'/turns',headers=headers,json=body)
        assert good.status_code == 200 and good.json()['state_version'] == 1
        calls = len(count)
        assert client.post(url+'/turns',headers=headers,json=body).json() == good.json()
        assert len(count) == calls


def test_launcher_preserves_only_explicit_openai_settings(tmp_path, monkeypatch):
    import os, runpy, sys
    from pathlib import Path
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]/'tools'))
    import serve_api
    monkeypatch.setenv('OPENAI_API_KEY',KEY)
    monkeypatch.setenv('DUOLINK_OPENAI_MODEL','gpt-6.2-sol')
    monkeypatch.setenv('DUOLINK_OPENAI_REASONING_EFFORT','low')
    monkeypatch.setenv('DUOLINK_OPENAI_TIMEOUT','30')
    monkeypatch.setenv('DUOLINK_OPENAI_MAX_OUTPUT_TOKENS','4096')
    monkeypatch.setenv('DUOLINK_DB_PATH','do-not-use.sqlite3')
    monkeypatch.setenv('VITE_AUTH_MODE','firebase')
    monkeypatch.setenv('DUOLINK_STORY_ARTWORK','do-not-use')
    old = dict(os.environ)
    observed = []
    class Server:
        def run(self):
            p = create_story_provider()
            assert p._key == KEY and p.model == 'gpt-6.2-sol' and p.timeout == 30 and p.max_output_tokens == 4096
            assert os.environ['DUOLINK_FINAL_API'] == '1' and os.environ['DUOLINK_STORY_MODE'] == 'director'
            assert 'VITE_AUTH_MODE' not in os.environ and 'DUOLINK_STORY_ARTWORK' not in os.environ
            assert Path(os.environ['DUOLINK_DB_PATH']).is_relative_to(tmp_path)
            observed.append(True)
    monkeypatch.setattr(serve_api,'build_server',lambda *args:Server())
    # The suite's existing permanent SQLite audit hook remains in force.
    monkeypatch.setattr(sys,'addaudithook',lambda _:None)
    launcher = tmp_path/'source/tools/serve_final_story.py'
    launcher.parent.mkdir(parents=True)
    launcher.write_bytes((Path(__file__).resolve().parents[2]/'tools/serve_final_story.py').read_bytes())
    monkeypatch.setattr(sys,'argv',[str(launcher),'--runtime',str(tmp_path/'launcher'),'--story-provider','openai'])
    try:
        runpy.run_path(str(launcher),run_name='__main__')
    finally:
        os.environ.clear(); os.environ.update(old)
    assert observed == [True]
