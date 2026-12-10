from concurrent.futures import ThreadPoolExecutor
import sqlite3

import pytest
from pydantic import ValidationError

from app.database.initial import test_world_initial_state as initial_state
from app.database.store import AccessDenied, GameStore, RequestConflict, SessionNotFound, StateConflict
from app.schemas.common import TurnRequest
from app.schemas.game import ChatMessage, GameState, Relationship, TurnResult


@pytest.fixture
def session(tmp_path):
    store = GameStore(tmp_path / 'game.db')
    state, token = store.create_session(initial_state())
    return store, state, token


def request(n='1', version=0, message='안녕?'):
    return TurnRequest(request_id=n, expected_state_version=version, message=message)


def commit(store, state, token, req):
    new = state.model_copy(update={'state_version': state.state_version + 1})
    return store.commit_turn(state.session_id, token, req, new,
                             ChatMessage(speaker='CHARACTER', character_id=state.scene.character_id, content='반가워!'))


def test_independent_sessions(session):
    store, state, token = session
    second, second_token = store.create_session(initial_state())
    assert second.session_id != state.session_id and second_token != token
    assert state.state_version == second.state_version == 0
    assert store.get_state(state.session_id, token) == state


def test_token_protection(session):
    store, state, token = session
    _, other_token = store.create_session(initial_state())
    with pytest.raises(AccessDenied):
        store.get_state(state.session_id, other_token)
    with pytest.raises(AccessDenied):
        store.list_messages(state.session_id, '')
    with pytest.raises(SessionNotFound):
        store.get_state('missing', token)
    with store.connection() as db:
        assert db.execute('SELECT token_hash FROM game_sessions WHERE session_id=?', (state.session_id,)).fetchone()[0] != token


def test_restore_and_log(session):
    store, state, token = session
    result = commit(store, state, token, request())
    reopened = GameStore(store.path)
    restored = reopened.get_state(state.session_id, token)
    assert restored.state_version == 1 and restored.scene == state.scene
    assert reopened.list_messages(state.session_id, token) == result.messages
    assert [m.content for m in result.messages] == ['안녕?', '반가워!']


def test_duplicate_and_conflict(session):
    store, state, token = session
    req = request()
    first = commit(store, state, token, req)
    assert store.prepare_turn(state.session_id, token, req) == first
    assert commit(store, state, token, req) == first
    assert len(store.list_messages(state.session_id, token)) == 2
    with pytest.raises(RequestConflict):
        store.prepare_turn(state.session_id, token, request(message='다른 말'))
    with pytest.raises(StateConflict):
        commit(store, state, token, request('2'))


def test_rollback(session):
    store, state, token = session
    with store.connection() as db:
        db.execute("CREATE TRIGGER reject_update BEFORE UPDATE ON game_sessions BEGIN SELECT RAISE(ABORT,'test failure'); END")
    with pytest.raises(sqlite3.IntegrityError):
        commit(store, state, token, request())
    assert store.get_state(state.session_id, token) == state
    assert store.list_messages(state.session_id, token) == []
    with store.connection() as db:
        assert db.execute('SELECT count(*) FROM turn_requests').fetchone()[0] == 0


def test_concurrent_turns(session):
    store, state, token = session
    def run(n):
        try:
            return commit(store, state, token, request(str(n)))
        except StateConflict:
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, [1, 2]))
    assert sum(isinstance(r, TurnResult) for r in results) == 1
    assert len(store.list_messages(state.session_id, token)) == 2


def test_pagination_and_isolation(session):
    store, state, token = session
    commit(store, state, token, request())
    new = store.get_state(state.session_id, token)
    commit(store, new, token, request('2', 1))
    latest = store.list_messages(state.session_id, token, limit=2)
    earlier = store.list_messages(state.session_id, token, limit=2, before_id=latest[0].message_id)
    assert [m.turn_id for m in latest] == ['2', '2']
    assert [m.turn_id for m in earlier] == ['1', '1']
    other, other_token = store.create_session(initial_state())
    assert store.list_messages(other.session_id, other_token) == []


def test_invalid_state(session):
    store, state, token = session
    with pytest.raises(ValidationError):
        Relationship(affection=101)
    with pytest.raises(ValidationError):
        GameState.model_validate(state.model_dump() | {'relationships': {}})
    with pytest.raises(ValueError):
        store.commit_turn(state.session_id, token, request(), state,
                         ChatMessage(speaker='CHARACTER', character_id='character_01', content='안녕'))
    assert store.get_state(state.session_id, token) == state
