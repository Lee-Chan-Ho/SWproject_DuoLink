import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.schemas.final_state import FinalProposal
from app.services.openai_provider import (
    OpenAIProvider, OpenAIProviderError, OpenAIOutputError, read_openai_key,
)
from final_story_support import proposal
from validation_support import settings


FIXTURE_KEY = 'sk-synthetic-test-key-only'


def response(content, status='completed'):
    return {'status': status, 'output': [{'type': 'message', 'role': 'assistant', 'status': 'completed', 'content': [content]}]}


def test_openai_supplies_final_proposal_and_director_commits_the_turn(tmp_path, monkeypatch):
    # This transport fixture never invokes real external Moderation.
    monkeypatch.setenv('DUOLINK_MODERATION', '0')
    calls = []

    def openai(request):
        assert request.url == 'https://api.openai.com/v1/responses'
        assert request.headers['Authorization'] == 'Bearer ' + FIXTURE_KEY
        payload = json.loads(request.content)
        calls.append(payload)
        assert payload['store'] is False
        schema = payload['text']['format']['schema']
        assert schema['additionalProperties'] is False
        assert 'social_kind' in schema['required'] and 'default' not in schema['properties']['social_kind']
        value = proposal().model_copy(update={'reply': '안녕하세요. 이번 학기에 어떤 수업을 듣고 계세요?'})
        return httpx.Response(200, json=response({'type': 'output_text', 'text': value.model_dump_json()}))

    provider = OpenAIProvider(api_key=FIXTURE_KEY, transport=httpx.MockTransport(openai))
    with TestClient(create_app(tmp_path/'game.sqlite3', media_settings=settings(tmp_path),
                               story_mode='director', provider=provider, enable_final_api=True)) as browser:
        game = browser.post('/api/sessions', json={'world_id': 'duolink_final', 'profile': {'name': '테스트', 'introduction': '비공개 프로필 예시'}}).json()
        path = '/api/sessions/' + game['state']['session_id']
        result = browser.post(path + '/turns', headers={'Authorization': 'Bearer '+game['session_token']}, json={
            'request_id': 'openai_fixture', 'expected_state_version': 0, 'message': '안녕하세요, 반가워요.',
        })
        assert result.status_code == 200
        assert result.json()['messages'][-1]['speaker'] == 'CHARACTER'
        assert result.json()['state_version'] == 1
        assert len(calls) == 1
        assert '비공개 프로필 예시' not in json.dumps(calls[0], ensure_ascii=False)


def test_openai_key_file_and_failures_do_not_expose_details(tmp_path):
    key_file = tmp_path/'key.env'
    key_file.write_text(FIXTURE_KEY, encoding='utf-8-sig')
    assert read_openai_key(key_file) == FIXTURE_KEY
    key_file.write_text(f'OPENAI_API_KEY="{FIXTURE_KEY}"\n', encoding='utf-8')
    assert read_openai_key(key_file) == FIXTURE_KEY

    def unavailable(_request):
        return httpx.Response(429, json={'error': {'message': 'private service detail'}})

    provider = OpenAIProvider(api_key=FIXTURE_KEY, transport=httpx.MockTransport(unavailable))
    with pytest.raises(OpenAIProviderError) as caught:
        provider.generate([], FinalProposal)
    assert caught.value.reason == 'rate_limit'
    assert str(caught.value) == 'OpenAI provider unavailable'
    assert FIXTURE_KEY not in str(caught.value)
    assert 'private service detail' not in str(caught.value)

    provider = OpenAIProvider(api_key=FIXTURE_KEY, transport=httpx.MockTransport(
        lambda _: httpx.Response(200, json=response({'type': 'refusal', 'refusal': 'private prompt detail'}))))
    with pytest.raises(OpenAIOutputError) as caught:
        provider.generate([], FinalProposal)
    assert caught.value.reason == 'refusal'
    assert str(caught.value) == 'OpenAI output rejected'
    assert FIXTURE_KEY not in str(caught.value)
    assert 'private prompt detail' not in str(caught.value)
