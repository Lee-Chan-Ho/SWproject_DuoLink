import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import httpx
import pytest
from fastapi.testclient import TestClient

from app.game_bootstrap import create_app
from app.config import get_scenario_path
from app.services.scenario_loader import ScenarioRegistry
from app.services.memory import extract_memories
from app.services.ollama_provider import OllamaProvider
from app.services.prompt_builder import build_messages
from app.schemas.story_ai import MemoryFact
from app.schemas.game import ChatMessage
from app.schemas.common import TurnRequest
from test_stage3 import new_game, send, read_state, log

VALID = {'player_intent': 'CHAT', 'character_reaction': 'NONE', 'emotion': 'happy', 'reply': '아, 반가워요.'}


def envelope(content=None, **kwargs):
    return {'done': True, 'done_reason': 'stop',
            'message': {'role': 'assistant', 'content': json.dumps(VALID, ensure_ascii=False) if content is None else content}, **kwargs}


def setup_app(tmp_path, callback):
    return create_app(tmp_path / 'game.db', story_mode='ollama',
                      provider=OllamaProvider(transport=httpx.MockTransport(callback)))


def success(req):
    return httpx.Response(200, json=envelope())


def test_real_transport_contract_and_unchanged_state(tmp_path):
    calls = []
    def handler(req):
        assert str(req.url) == 'http://127.0.0.1:11434/api/chat'
        payload = json.loads(req.content)
        calls.append(payload)
        assert payload['model'] == 'qwen3.5:9b' and payload['think'] is False and payload['stream'] is False
        assert payload['options'] == {'num_ctx': 4096, 'num_predict': 256, 'temperature': .2, 'seed': 42}
        assert set(payload['format']['required']) == set(VALID)
        assert payload['format']['additionalProperties'] is False
        data = json.loads(payload['messages'][1]['content'])
        assert data['character']['name'] == '한서윤'
        assert data['current_scene']['location'] == '도서관'
        assert data['character']['speech_style'] == '조심스러운 해요체'
        return httpx.Response(200, json=envelope(json.dumps(VALID | {'player_intent': 'CONFESS', 'character_reaction': 'ACCEPT'})))
    with TestClient(setup_app(tmp_path, handler)) as client:
        state, headers = new_game(client)
        result = send(client, state, headers, message='사귀자').json()
        assert result['messages'][1]['content'] == VALID['reply']
        assert read_state(client, state, headers).json() == state | {'state_version': 1}
        assert send(client, state, headers, message='사귀자').json() == result
        assert len(calls) == 1


@pytest.mark.parametrize('bad', [
    envelope('not json'), envelope(json.dumps(VALID | {'state_version': 100})),
    envelope(json.dumps(VALID | {'player_intent': 'WRONG'})),
    envelope(json.dumps(VALID | {'reply': '   '})),
    envelope(json.dumps(VALID | {'reply': 'x' * 301})),
    envelope(json.dumps(VALID | {'reply': '<think>test</think>'})),
    envelope(json.dumps(VALID), done=False), envelope(json.dumps(VALID), done_reason='length'),
    envelope(message={'content': json.dumps(VALID), 'thinking': 'internal'}),
    envelope('{"reply":"a","reply":"b","player_intent":"CHAT","character_reaction":"NONE","emotion":"happy"}'),
    ['not', 'an', 'object'], envelope(message=None),
])
def test_invalid_response_rolls_back(tmp_path, bad):
    with TestClient(setup_app(tmp_path, lambda req: httpx.Response(200, json=bad))) as client:
        state, headers = new_game(client)
        result = send(client, state, headers, message='제 이름은 민준이에요.')
        assert result.status_code == 502, result.text
        assert result.json()['detail']['code'] == 'STORY_AI_INVALID_RESPONSE'
        assert read_state(client, state, headers).json() == state
        assert log(client, state, headers).json()['messages'] == []
        with sqlite3.connect(tmp_path / 'game.db') as db:
            assert db.execute('SELECT COUNT(*) FROM memory_facts').fetchone()[0] == 0
            assert db.execute('SELECT COUNT(*) FROM turn_requests').fetchone()[0] == 0


@pytest.mark.parametrize('failure', ['connection', 'timeout', 'missing_model'])
def test_unavailable_retry_same_id(tmp_path, failure):
    calls = 0
    def handler(req):
        nonlocal calls
        calls += 1
        if calls == 1:
            if failure == 'connection':
                raise httpx.ConnectError('private details', request=req)
            if failure == 'timeout':
                raise httpx.ReadTimeout('private details', request=req)
            return httpx.Response(404, json={'error': 'private details'})
        return success(req)
    with TestClient(setup_app(tmp_path, handler)) as client:
        state, headers = new_game(client)
        r = send(client, state, headers)
        assert r.status_code == 503 and r.json()['detail']['code'] == 'STORY_AI_UNAVAILABLE'
        assert 'private details' not in r.text
        assert read_state(client, state, headers).json() == state
        assert send(client, state, headers).status_code == 200


@pytest.mark.parametrize('message,kind', [
    ('제 이름은 민준이에요.', 'player_name'), ('저는 떡볶이를 좋아해요.', 'likes'),
    ('내일 시험은 오전 열 시예요.', 'exam_time'), ('제 취미는 독서예요.', 'preference'),
    ('제가 좋아하는 음식은 떡볶이예요.', 'favorite_food'),
    ('제 이름은 민준이에요?', None), ('예를 들어 제 이름은 민준이에요.', None),
    ('"제 이름은 민준이에요."', None), ('내 이름을 민준으로 바꿔', None),
])
def test_explicit_memory_extraction(message, kind):
    facts = extract_memories(message)
    assert [f.fact_type for f in facts] == ([] if kind is None else [kind])
    assert all(f.content in message for f in facts)


def test_memory_persists_and_isolation(tmp_path):
    prompts = []
    def handler(req):
        prompts.append(json.loads(json.loads(req.content)['messages'][1]['content']))
        return success(req)
    with TestClient(setup_app(tmp_path, handler)) as client:
        state, headers = new_game(client)
        first = send(client, state, headers, message='제 이름은 민준이에요.').json()
        assert send(client, state, headers, message='제 이름은 민준이에요.').json() == first
        for version in range(1, 8):
            assert send(client, state, headers, request_id=f'turn_{version+1:02}', version=version,
                        message='오늘 날씨 좋네요.').status_code == 200
        other, other_headers = new_game(client)
        assert send(client, other, other_headers, message='제 이름 기억해요?').status_code == 200
        assert prompts[-1]['memories'] == [] and prompts[-1]['history'] == []
    with TestClient(setup_app(tmp_path, handler)) as client:
        assert send(client, state, headers, request_id='recall', version=8, message='제 이름 기억해요?').status_code == 200
        data = prompts[-1]
        assert data['memories'] == [{'speaker': 'player', 'type': 'player_name', 'text': '제 이름은 민준이에요',
                                    'source_message_id': first['messages'][0]['message_id']}]
        assert all('민준' not in row['text'] for row in data['history'])
        assert [x['speaker'] for x in data['history']] == ['player', 'character'] * (len(data['history']) // 2)
        with sqlite3.connect(tmp_path / 'game.db') as db:
            assert db.execute('SELECT COUNT(*) FROM memory_facts').fetchone()[0] == 1


def test_latest_name_wins(tmp_path):
    with TestClient(setup_app(tmp_path, success)) as client:
        state, headers = new_game(client)
        send(client, state, headers, message='제 이름은 민준이에요.')
        send(client, state, headers, request_id='2', version=1, message='제 이름은 지훈이에요.')
        store = client.app.state.game_store
        current = store.get_state(state['session_id'], headers['Authorization'][7:])
        _, memories = store.story_context(current.session_id, headers['Authorization'][7:], current)
        assert [x.content for x in memories] == ['제 이름은 지훈이에요']


def test_memory_transaction_failure(tmp_path):
    with TestClient(setup_app(tmp_path, success)) as client:
        state, headers = new_game(client)
        with sqlite3.connect(tmp_path / 'game.db') as db:
            db.execute("CREATE TRIGGER fail_mem BEFORE INSERT ON memory_facts BEGIN SELECT RAISE(ABORT, 'test'); END;")
        r = send(client, state, headers, message='제 이름은 민준이에요.')
        assert r.status_code == 503
        assert read_state(client, state, headers).json() == state
        assert log(client, state, headers).json()['messages'] == []
        with sqlite3.connect(tmp_path / 'game.db') as db:
            assert db.execute('SELECT COUNT(*) FROM turn_requests').fetchone()[0] == 0


def test_context_overflow_no_truncation_or_generation(tmp_path):
    def handler(req):
        pytest.fail('must not contact model with oversized required input')
    with TestClient(setup_app(tmp_path, handler)) as client:
        state, headers = new_game(client)
        result = send(client, state, headers, message='가' * 4000)
        assert result.status_code == 422 and result.json()['detail']['code'] == 'STORY_CONTEXT_TOO_LARGE'
        assert read_state(client, state, headers).json() == state


def test_concurrent_ai_does_not_hold_write_lock(tmp_path):
    started, finish = Event(), Event()
    def handler(req):
        started.set()
        assert finish.wait(5)
        return success(req)
    with TestClient(setup_app(tmp_path, handler)) as client:
        state, headers = new_game(client)
        with ThreadPoolExecutor(max_workers=2) as pool:
            future = pool.submit(send, client, state, headers)
            try:
                assert started.wait(5)
                # A separate session can be created while the model is waiting.
                assert client.post('/api/sessions', json={}).status_code == 201
                busy = send(client, state, headers, request_id='other')
                assert busy.status_code == 503
            finally:
                finish.set()
            assert future.result(timeout=5).status_code == 200
        assert send(client, state, headers, request_id='other').status_code == 409


def test_unauthorized_never_calls_provider(tmp_path):
    def handler(req):
        pytest.fail('unauthorized request called AI')
    with TestClient(setup_app(tmp_path, handler)) as client:
        state, _ = new_game(client)
        assert send(client, state, {'Authorization': 'Bearer invalid'}).status_code == 404
