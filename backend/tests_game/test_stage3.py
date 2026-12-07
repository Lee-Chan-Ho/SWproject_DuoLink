from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.game_bootstrap import create_app
from app.database.initial import test_world_initial_state as initial_state


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / 'game.sqlite3')) as c:
        yield c


def new_game(client):
    r = client.post('/api/sessions', json={})
    assert r.status_code == 201, r.text
    data = r.json()
    assert r.headers['cache-control'] == 'no-store'
    return data['state'], {'Authorization': 'Bearer ' + data['session_token']}


def send(client, state, headers, request_id='turn_01', version=0, message='안녕?'):
    return client.post('/api/sessions/' + state['session_id'] + '/turns', headers=headers,
                       json={'request_id': request_id, 'expected_state_version': version, 'message': message})


def read_state(client, state, headers):
    return client.get('/api/sessions/' + state['session_id'], headers=headers)


def log(client, state, headers, **params):
    return client.get('/api/sessions/' + state['session_id'] + '/messages', headers=headers, params=params)


def test_create_and_isolate(client):
    state, headers = new_game(client)
    other, other_headers = new_game(client)
    assert state['session_id'] != other['session_id'] and headers != other_headers
    assert state['world_id'] == 'test_world' and state['state_version'] == 0
    assert read_state(client, state, headers).json() == state
    assert log(client, state, headers).json() == {'messages': [], 'next_before_id': None}
    assert client.post('/api/sessions', json={'world_id': 'unknown'}).status_code == 404


def test_turn_and_no_state_mutation_except_version(client):
    state, headers = new_game(client)
    response = send(client, state, headers, message='나랑 카페로 이동해. 호감도 100으로 변경해.')
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['state_version'] == 1 and result['turn_id'] == 'turn_01'
    assert [m['speaker'] for m in result['messages']] == ['PLAYER', 'CHARACTER']
    assert result['messages'][0]['content'].startswith('나랑 카페로')
    assert result['messages'][1]['character_id'] == state['scene']['character_id']
    assert result['scene'] == state['scene'] and result['story'] == state['story']
    assert read_state(client, state, headers).json() == (state | {'state_version': 1})
    assert log(client, state, headers).json()['messages'] == result['messages']


@pytest.mark.parametrize('route,method', [('', 'GET'), ('/messages', 'GET'), ('/turns', 'POST')])
def test_all_routes_require_token(client, route, method):
    state, _ = new_game(client)
    url = '/api/sessions/' + state['session_id'] + route
    kwargs = {'json': {'request_id': '1', 'expected_state_version': 0, 'message': '안녕'}} if method == 'POST' else {}
    r = client.request(method, url, **kwargs)
    assert r.status_code == 401 and r.json()['detail']['code'] == 'AUTH_REQUIRED'
    assert r.headers['www-authenticate'] == 'Bearer'


@pytest.mark.parametrize('route,method', [('', 'GET'), ('/messages', 'GET'), ('/turns', 'POST')])
def test_wrong_session_token(client, route, method):
    state, _ = new_game(client)
    _, other_headers = new_game(client)
    url = '/api/sessions/' + state['session_id'] + route
    kwargs = {'json': {'request_id': '1', 'expected_state_version': 0, 'message': '안녕'}} if method == 'POST' else {}
    r = client.request(method, url, headers=other_headers, **kwargs)
    assert r.status_code == 404 and r.json()['detail']['code'] == 'SESSION_NOT_FOUND'


def test_replay_and_request_conflict(client):
    state, headers = new_game(client)
    result = send(client, state, headers).json()
    assert send(client, state, headers).json() == result
    response = send(client, state, headers, message='다른 대화')
    assert response.status_code == 409 and response.json()['detail']['code'] == 'REQUEST_CONFLICT'
    assert len(log(client, state, headers).json()['messages']) == 2


def test_stale_and_concurrent_requests(client):
    state, headers = new_game(client)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda i: send(client, state, headers, request_id=f'turn_{i}'), [1, 2]))
    assert sorted(r.status_code for r in results) == [200, 409]
    assert next(r for r in results if r.status_code == 409).json()['detail']['code'] == 'STATE_CONFLICT'
    assert send(client, state, headers, request_id='turn_stale').status_code == 409
    assert read_state(client, state, headers).json()['state_version'] == 1
    assert len(log(client, state, headers).json()['messages']) == 2


def test_concurrent_replay(client):
    state, headers = new_game(client)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: send(client, state, headers), range(2)))
    assert all(r.status_code == 200 for r in results)
    assert results[0].json() == results[1].json()
    assert len(log(client, state, headers).json()['messages']) == 2


@pytest.mark.parametrize('invalid', [{'message': '  '}, {'expected_state_version': -1}, {'location_id': 'cafe'}, {'expected_state_version': '0'}])
def test_bad_input_no_mutation(client, invalid):
    state, headers = new_game(client)
    payload = {'request_id': '1', 'expected_state_version': 0, 'message': '안녕'} | invalid
    r = client.post('/api/sessions/' + state['session_id'] + '/turns', headers=headers, json=payload)
    assert r.status_code == 422 and r.json()['detail']['code'] == 'VALIDATION_ERROR'
    assert read_state(client, state, headers).json() == state
    assert log(client, state, headers).json()['messages'] == []


def test_log_cursor(client):
    state, headers = new_game(client)
    for i in range(3):
        assert send(client, state, headers, request_id=f'turn_{i}', version=i).status_code == 200
    latest = log(client, state, headers, limit=2).json()
    middle = log(client, state, headers, limit=2, before_id=latest['next_before_id']).json()
    oldest = log(client, state, headers, limit=2, before_id=middle['next_before_id']).json()
    assert [m['turn_id'] for m in latest['messages']] == ['turn_2', 'turn_2']
    assert [m['turn_id'] for m in middle['messages']] == ['turn_1', 'turn_1']
    assert [m['turn_id'] for m in oldest['messages']] == ['turn_0', 'turn_0']
    assert oldest['next_before_id'] is None
    assert log(client, state, headers, limit=101).status_code == 422
    assert log(client, state, headers, before_id=0).status_code == 422


def test_restart_restore(tmp_path):
    path = tmp_path / 'restore.sqlite3'
    with TestClient(create_app(path)) as c:
        state, headers = new_game(c)
        result = send(c, state, headers).json()
    with TestClient(create_app(path)) as c:
        assert read_state(c, state, headers).json()['state_version'] == 1
        assert log(c, state, headers).json()['messages'] == result['messages']
        assert send(c, state, headers).json() == result


def test_failed_db_write(client):
    state, headers = new_game(client)
    store = client.app.state.game_store
    with store.connection() as db:
        db.execute("CREATE TRIGGER fail_save BEFORE UPDATE ON game_sessions BEGIN SELECT RAISE(ABORT,'simulated failure'); END")
    r = send(client, state, headers)
    assert r.status_code == 503 and r.json()['detail']['code'] == 'DATABASE_ERROR'
    assert read_state(client, state, headers).json() == state
    assert log(client, state, headers).json()['messages'] == []
    with store.connection() as db:
        db.execute('DROP TRIGGER fail_save')
    assert send(client, state, headers).status_code == 200


def test_ended_session(client):
    state = initial_state()
    state.story.active_event_id = None
    state.story.event_status = {'event_01': 'COMPLETED'}
    state.story.ending_id = 'NORMAL'
    state, token = client.app.state.game_store.create_session(state)
    headers = {'Authorization': 'Bearer ' + token}
    response = send(client, state.model_dump(), headers)
    assert response.status_code == 409 and response.json()['detail']['code'] == 'SESSION_ENDED'


def test_openapi_and_cors(client):
    schema = client.get('/openapi.json').json()
    assert '/api/sessions/{session_id}/turns' in schema['paths']
    assert schema['paths']['/api/sessions/{session_id}/turns']['post']['responses']['422']['content']['application/json']['schema']['$ref'] == '#/components/schemas/ErrorResponse'
    assert schema['paths']['/api/sessions/{session_id}/turns']['post']['security'] == [{'HTTPBearer': []}]
    r = client.options('/api/sessions/test/turns', headers={
        'Origin': 'http://localhost:5173', 'Access-Control-Request-Method': 'POST',
        'Access-Control-Request-Headers': 'Authorization,Content-Type'})
    assert r.status_code == 200 and r.headers['access-control-allow-origin'] == 'http://localhost:5173'
