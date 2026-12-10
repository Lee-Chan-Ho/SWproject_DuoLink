import base64
from hashlib import sha256
import io
import json
from types import SimpleNamespace
import wave

import httpx
from fastapi.testclient import TestClient

from app.api import final_sessions
from app.config import get_ollama_settings
from app.main import create_app
from app.media_api.schemas import RegisterScope
from app.services.ollama_provider import OllamaProvider
from final_story_support import PlannedProvider, proposal
from test_final_api_s1 import factory
from validation_support import FakeVerifier, grant


def test_shared_npc_voice_plays_only_an_exact_confirmed_line(tmp_path, monkeypatch):
    from app.media_bootstrap import Settings

    token, origin = 'Bearer fixture-player', 'https://game.example'
    verifier = FakeVerifier({token: grant('player', 'scope_player', frozenset({'media:read'}))})
    provider = PlannedProvider()
    app = create_app(tmp_path/'game.sqlite3', media_settings=Settings(tmp_path/'media.sqlite3'), session_verifier=verifier,
                     enable_final_api=True, firebase_game_accounts=True, story_mode='director', provider=provider)
    with io.BytesIO() as buffer:
        with wave.open(buffer, 'wb') as pcm:
            pcm.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            pcm.writeframes(b'\x01\x00' * 240)
        wav = buffer.getvalue()
    pack = tmp_path/'pack'
    pack.mkdir()
    (pack/'fixture.wav').write_bytes(wav)
    manifest = pack/'approved_voice.json'
    def write_manifest(line):
        from app.schemas.final_state import FinalRuntime
        clips = [{'text':text,'file':'fixture.wav','sha256':sha256(wav).hexdigest()}
                 for text in (line, FinalRuntime.model_fields['opening_reply'].default)]
        manifest.write_text(json.dumps({'schema':1,'clips':clips}), encoding='utf-8')
    line = '안녕하세요. 한서윤이에요. 우리 이야기, 같이 시작해 볼까요?'
    write_manifest(line)
    monkeypatch.setenv('DUOLINK_STORY_VOICE_PACK', str(pack))
    headers = {'Authorization': token, 'Origin': origin}
    path = '/api/account/game/voice/npc-preview'
    with TestClient(app, base_url=origin, client=('192.0.2.1', 1234)) as client:
        app.state.repository.register_scope(RegisterScope(scope_id='scope_player', kind='USER', principal_id='player'))
        assert client.get('/api/account/game/voice', headers=headers).json() == {
            'available': False, 'heroine_available': True, 'heroine_mode': 'saved',
        }
        assert client.post(path, json={}).status_code == 401
        assert client.post(path, json={}, headers={**headers,'Origin':'https://other.example'}).status_code == 403
        assert client.post(path, json={}, headers=headers).content == wav
        created = client.post('/api/sessions', headers=headers, json={'world_id':'duolink_final','profile':{'name':'테스트'}})
        assert created.status_code == 201
        final = '/api/sessions/' + created.json()['state']['session_id'] + '/final'
        context = client.get(final, headers=headers).json()['scene_mapping']['context_id']
        opening = {'speaker':'CHARACTER','context_id':context,'message_id':'final_opening'}
        assert client.post(final+'/voice', headers=headers, json=opening).content == wav
        assert client.post(final+'/voice', headers=headers, json={**opening,'context_id':'old'}).status_code == 409
        write_manifest(line.replace('?', '.'))
        from app.services.story_voice import configured_pack
        configured_pack.cache_clear()
        response = client.post(path, json={}, headers=headers)
        assert response.status_code == 404 and response.json()['detail']['code'] == 'FINAL_VOICE_CLIP_MISSING'
        monkeypatch.setenv('DUOLINK_REMOTE_NPC_VOICE', '1')
        monkeypatch.setattr(final_sessions, 'configured_heroine', lambda: None)
        unavailable = client.post(path, json={}, headers=headers)
        assert unavailable.status_code == 503 and unavailable.json()['detail']['code'] == 'FINAL_VOICE_V2_UNAVAILABLE'
        monkeypatch.setattr(final_sessions, 'configured_heroine', lambda: object())
        synthesized = []
        def synthesize(_profile, text):
            synthesized.append(text)
            return text.encode()
        monkeypatch.setattr(final_sessions, 'synthesize_heroine', synthesize)
        assert client.get(final+'/voice', headers=headers).json()['heroine_mode'] == 'v2'
        assert client.post(final+'/voice', headers=headers, json=opening).content == wav
        assert synthesized == []
        assert client.post(path, json={}, headers=headers).content == line.encode()
        player_line = '함께 이야기하고 싶어요.'
        provider.set(player_line, proposal())
        turn = client.post(final.removesuffix('/final')+'/turns', headers=headers, json={
            'request_id':'voice_test', 'expected_state_version':0, 'message':player_line,
        })
        assert turn.status_code == 200
        npc = next(message for message in turn.json()['messages'] if message['speaker'] == 'CHARACTER')
        context = client.get(final, headers=headers).json()['scene_mapping']['context_id']
        reply = client.post(final+'/voice', headers=headers, json={
            'speaker':'CHARACTER', 'context_id':context, 'message_id':f'bmsg_{npc["message_id"]}',
        })
        assert reply.status_code == 200 and reply.content == npc['content'].encode()
        assert synthesized == [line, npc['content']]


def test_account_can_preview_voice_before_creating_a_game(tmp_path, monkeypatch):
    from app.media_bootstrap import Settings

    token = 'Bearer fixture-player'
    verifier = FakeVerifier({token: grant('player', 'scope_player', frozenset({'media:read'}))})
    app = create_app(tmp_path/'game.sqlite3', media_settings=Settings(tmp_path/'media.sqlite3'), session_verifier=verifier,
                     enable_final_api=True, firebase_game_accounts=True)
    monkeypatch.setattr(final_sessions, 'configured_voice', lambda: SimpleNamespace(adapter='fixture-v1'))
    monkeypatch.setattr(final_sessions, 'synthesize_voice', lambda _engine, sample, transcript, text: sample + text.encode())
    monkeypatch.setattr(final_sessions, 'configured_heroine', lambda: object())
    monkeypatch.setattr(final_sessions, 'synthesize_heroine', lambda _profile, text: text.encode())
    origin = 'http://127.0.0.1:5186'
    headers = {'Authorization': token, 'Origin': origin}
    path = '/api/account/game/voice/preview'
    body = {'reference': 'c2FtcGxl', 'transcript': '내 목소리', 'preview': '안녕하세요'}
    with TestClient(app, base_url=origin, client=('127.0.0.1', 1234)) as client:
        app.state.repository.register_scope(RegisterScope(scope_id='scope_player', kind='USER', principal_id='player'))
        assert client.get('/api/account/game/latest', headers=headers).json()['session_id'] is None
        assert client.post(path, json=body).status_code == 401
        assert client.post(path, headers={**headers, 'X-Forwarded-For': '192.0.2.1'}, json=body).status_code == 403
        assert client.post(path, headers=headers, json={**body, 'context_id': 'unrelated'}).status_code == 422
        response = client.post(path, headers=headers, json=body)
        assert response.status_code == 200 and response.content == b'sample' + '안녕하세요'.encode()
        assert response.headers['Cache-Control'] == 'private, no-store'
        npc_path = '/api/account/game/voice/npc-preview'
        assert client.post(npc_path, json={}).status_code == 401
        assert client.post(npc_path, headers={**headers, 'Origin': 'http://elsewhere.invalid'}, json={}).status_code == 403
        npc = client.post(npc_path, headers=headers, json={})
        assert npc.status_code == 200 and '한서윤이에요' in npc.content.decode()
        assert npc.headers['Content-Type'] == 'audio/wav'
        assert client.get('/api/account/game/latest', headers=headers).json()['session_id'] is None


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


def test_remote_player_voice_requires_https_account_and_opt_in(tmp_path, monkeypatch):
    from app.media_bootstrap import Settings

    origin = 'https://game.example'
    headers = {'Authorization': 'Bearer player', 'Origin': origin, 'X-Forwarded-For': '192.0.2.1'}
    other_headers = {**headers, 'Authorization': 'Bearer other'}
    verifier = FakeVerifier({
        'Bearer player': grant('player', 'scope_player', frozenset({'media:read'})),
        'Bearer other': grant('other', 'scope_other', frozenset({'media:read'})),
    })
    provider = PlannedProvider()
    app = create_app(tmp_path/'game.sqlite3', media_settings=Settings(tmp_path/'media.sqlite3'),
                     session_verifier=verifier, enable_final_api=True, firebase_game_accounts=True,
                     story_mode='director', provider=provider)
    monkeypatch.delenv('DUOLINK_REMOTE_PLAYER_VOICE', raising=False)
    monkeypatch.setenv('DUOLINK_REMOTE_NPC_VOICE', '1')
    monkeypatch.setattr(final_sessions, 'configured_voice', lambda: SimpleNamespace(adapter='fixture-v1'))
    calls = []

    def synthesize(_engine, audio, transcript, text):
        calls.append((audio, transcript, text))
        return b'fixture-wav'

    monkeypatch.setattr(final_sessions, 'synthesize_voice', synthesize)
    status = '/api/account/game/voice'
    preview = status + '/preview'
    sample = {'reference': 'c2FtcGxl', 'transcript': '내 목소리'}
    body = {**sample, 'preview': '안녕하세요'}
    with TestClient(app, base_url=origin, client=('127.0.0.1', 1234)) as client:
        for principal in ('player', 'other'):
            app.state.repository.register_scope(RegisterScope(
                scope_id=f'scope_{principal}', kind='USER', principal_id=principal,
            ))
        assert client.get(status, headers=headers).json()['available'] is False
        assert client.post(preview, headers=headers, json=body).status_code == 403
        monkeypatch.setenv('DUOLINK_REMOTE_PLAYER_VOICE', '1')
        assert client.get(status, headers=headers).json()['player_model'] == 'v1'
        assert client.post(preview, json=body).status_code == 401
        assert client.post(preview, headers={**headers, 'Origin': 'https://other.example'}, json=body).status_code == 403
        assert client.get('http://game.example' + status, headers=headers).json()['available'] is False
        assert client.post('http://game.example' + preview, headers={**headers, 'Origin': 'http://game.example'},
                           json=body).status_code == 403
        response = client.post(preview, headers=headers, json=body)
        assert response.status_code == 200 and response.content == b'fixture-wav'
        assert response.headers['Cache-Control'] == 'private, no-store'

        created = client.post('/api/sessions', headers=headers,
                              json={'world_id':'duolink_final', 'profile':{'name':'테스트'}})
        assert created.status_code == 201
        session = '/api/sessions/' + created.json()['state']['session_id']
        line = '함께 이야기하고 싶어요.'
        provider.set(line, proposal())
        turn = client.post(session + '/turns', headers=headers, json={
            'request_id':'remote_player_voice', 'expected_state_version':0, 'message':line,
        })
        assert turn.status_code == 200
        player = next(message for message in turn.json()['messages'] if message['speaker'] == 'PLAYER')
        context = client.get(session + '/final', headers=headers).json()['scene_mapping']['context_id']
        voice = session + '/final/voice'
        chat = {**sample, 'context_id':context, 'message_id':f'bmsg_{player["message_id"]}'}
        assert client.get(voice, headers=headers).json()['player_model'] == 'v1'
        assert client.post(voice, headers=other_headers, json=chat).status_code == 404
        assert client.post(voice, headers=headers, json={**chat, 'context_id':'old'}).status_code == 409
        assert client.post(voice, headers=headers, json=chat).content == b'fixture-wav'
        assert calls == [(b'sample', '내 목소리', '안녕하세요'), (b'sample', '내 목소리', line)]


def test_local_voice_preview_and_confirmed_chat_are_separate(tmp_path, monkeypatch):
    calls = []
    heroine_calls = []
    heroine_profile = object()
    captures = tmp_path/'greeting-captures'
    monkeypatch.setenv('DUOLINK_FIRST_GREETING_CAPTURE', str(captures))
    monkeypatch.setattr(final_sessions, 'configured_voice', lambda: SimpleNamespace(adapter='fixture-v1'))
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
        assert browser.get(voice, headers=headers).json() == {
            'available': True, 'player_model': 'v1', 'heroine_available': True, 'heroine_mode': 'v2',
        }
        assert browser.post(voice, headers={**headers, 'Origin': 'http://outside.invalid'}, json={**body, 'preview': '시험'}).status_code == 403
        assert browser.post(voice, headers={**headers, 'X-Forwarded-For': '192.0.2.1'}, json={**body, 'preview': '시험'}).status_code == 403
        assert browser.post(voice, headers=headers, json={**body, 'reference': '?', 'preview': '시험'}).status_code == 422
        preview = browser.post(voice, headers=headers, json={**body, 'preview': '새로운 문장입니다.'})
        assert preview.status_code == 200 and 'no-store' in preview.headers['Cache-Control']
        assert preview.headers['Content-Type'] == 'audio/wav' and preview.content == b'fixture-wav'
        assert browser.get(path + '/messages', headers=headers).json()['messages'] == []
        initial = browser.get(path + '/final', headers=headers).json()
        opening = {'speaker': 'CHARACTER', 'context_id': initial['scene_mapping']['context_id'], 'message_id': 'final_opening'}
        assert not captures.exists()
        opening_wav = browser.post(voice, headers=headers, json=opening).content
        assert opening_wav == b'heroine-wav'
        [captured] = captures.glob('*/first-greeting.wav')
        assert captured.read_bytes() == opening_wav
        manifest = json.loads((captured.parent/'inventory.json').read_text(encoding='utf-8'))
        assert manifest['clips'] == [{'file':captured.name,'text':initial['opening_reply'],'sha256':sha256(opening_wav).hexdigest()}]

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
        assert list(captures.glob('*/first-greeting.wav')) == [captured]
        assert heroine_calls == [initial['opening_reply'], npc['content']]
        assert calls == [
            (b'fixture-pcm', '제 목소리입니다.', '새로운 문장입니다.'),
            (b'fixture-pcm', '제 목소리입니다.', '함께 이야기하고 싶어요.'),
        ]
