import base64
import json

import httpx
from fastapi.testclient import TestClient

from app.api import final_sessions
from app.config import get_ollama_settings
from app.services.ollama_provider import OllamaProvider
from final_story_support import proposal
from test_final_api_s1 import factory


def test_local_voice_releases_story_model_memory_between_turn_and_speech(monkeypatch):
    keep_alive = []

    def ollama(request):
        keep_alive.append(json.loads(request.content)['keep_alive'])
        return httpx.Response(200, json={'done': True, 'done_reason': 'stop',
                                        'message': {'content': proposal().model_dump_json()}})

    transport = httpx.MockTransport(ollama)
    OllamaProvider(**get_ollama_settings(), transport=transport).generate([], response_model=type(proposal()))
    monkeypatch.setenv('DUOLINK_FINAL_VOICE_PYTHON', 'isolated-python')
    monkeypatch.setenv('DUOLINK_FINAL_VOICE_MODEL', 'local-model')
    OllamaProvider(**get_ollama_settings(), transport=transport).generate([], response_model=type(proposal()))
    assert keep_alive == ['15m', 0]


def test_local_voice_preview_and_confirmed_chat_are_separate(tmp_path, monkeypatch):
    calls = []
    heroine_calls = []
    heroine_profile = object()
    monkeypatch.setattr(final_sessions, 'configured_voice', lambda: object())
    monkeypatch.setattr(final_sessions, 'configured_heroine', lambda: heroine_profile)

    def synthesize(_engine, audio, transcript, text):
        calls.append((audio, transcript, text))
        return b'fixture-wav'

    monkeypatch.setattr(final_sessions, 'synthesize_voice', synthesize)
    def synthesize_heroine(profile, text):
        assert profile is heroine_profile
        heroine_calls.append(text)
        return b'heroine-wav'

    monkeypatch.setattr(final_sessions, 'synthesize_heroine', synthesize_heroine)
    class Provider:
        context = 4096

        def generate(self, messages, response_model=None):
            return proposal()

    origin = 'http://127.0.0.1:5182'
    with TestClient(factory(tmp_path, Provider()), base_url=origin, client=('127.0.0.1', 1234)) as browser:
        game = browser.post('/api/sessions', json={'world_id': 'duolink_final', 'profile': {'name': '준혁'}}).json()
        path = '/api/sessions/' + game['state']['session_id']
        headers = {'Authorization': 'Bearer ' + game['session_token'], 'Origin': origin}
        voice = path + '/final/voice'
        body = {'reference': base64.b64encode(b'fixture-pcm').decode(), 'transcript': '제 목소리입니다.'}
        assert browser.get(voice).status_code == 401
        assert browser.get(voice, headers=headers).json() == {'available': True, 'heroine_available': True}
        assert browser.post(voice, headers={**headers, 'Origin': 'http://outside.invalid'}, json={**body, 'preview': '시험'}).status_code == 403
        assert browser.post(voice, headers={**headers, 'X-Forwarded-For': '192.0.2.1'}, json={**body, 'preview': '시험'}).status_code == 403
        assert browser.post(voice, headers=headers, json={**body, 'reference': '?', 'preview': '시험'}).status_code == 422
        preview = browser.post(voice, headers=headers, json={**body, 'preview': '새로운 문장입니다.'})
        assert preview.status_code == 200 and 'no-store' in preview.headers['Cache-Control']
        assert preview.headers['Content-Type'] == 'audio/wav' and preview.content == b'fixture-wav'
        assert browser.get(path + '/messages', headers=headers).json()['messages'] == []
        initial = browser.get(path + '/final', headers=headers).json()
        opening = {'speaker': 'CHARACTER', 'context_id': initial['scene_mapping']['context_id'], 'message_id': 'final_opening'}
        assert browser.post(voice, headers=headers, json=opening).content == b'heroine-wav'

        turn = browser.post(path + '/turns', headers=headers, json={
            'request_id': 'voice_test', 'expected_state_version': 0, 'message': '함께 이야기하고 싶어요.',
        }).json()
        messages = turn['messages']
        player = next(message for message in messages if message['speaker'] == 'PLAYER')
        npc = next(message for message in messages if message['speaker'] == 'CHARACTER')
        context = browser.get(path + '/final', headers=headers).json()['scene_mapping']['context_id']
        chat = {**body, 'context_id': context, 'message_id': f"bmsg_{player['message_id']}"}
        assert browser.post(voice, headers=headers, json={**chat, 'context_id': 'old'}).status_code == 409
        assert browser.post(voice, headers=headers, json={**chat, 'message_id': f"bmsg_{npc['message_id']}"}).status_code == 409
        assert browser.post(voice, headers=headers, json=chat).status_code == 200
        heroine = {'speaker': 'CHARACTER', 'context_id': context, 'message_id': f"bmsg_{npc['message_id']}"}
        assert browser.post(voice, headers=headers, json={**heroine, 'context_id': 'old'}).status_code == 409
        assert browser.post(voice, headers=headers, json={**heroine, 'message_id': chat['message_id']}).status_code == 409
        assert browser.post(voice, headers=headers, json={**heroine, 'transcript': '임의 문장'}).status_code == 422
        reply = browser.post(voice, headers=headers, json=heroine)
        assert reply.status_code == 200 and reply.content == b'heroine-wav'
        assert heroine_calls == [initial['opening_reply'], npc['content']]
        assert calls == [
            (b'fixture-pcm', '제 목소리입니다.', '새로운 문장입니다.'),
            (b'fixture-pcm', '제 목소리입니다.', '함께 이야기하고 싶어요.'),
        ]
