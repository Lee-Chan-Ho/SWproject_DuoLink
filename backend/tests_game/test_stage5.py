import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.database.initial import test_world_initial_state as legacy_initial
from app.database.store import GameStore
from app.game_bootstrap import create_app
from app.schemas.common import TurnRequest
from app.schemas.game import ChatMessage
from app.services.scenario_loader import ScenarioConfigError, ScenarioRegistry

SOURCE = Path(__file__).resolve().parents[2] / 'game_data' / 'scenarios'


@pytest.fixture
def root(tmp_path):
    return Path(shutil.copytree(SOURCE, tmp_path / 'scenarios'))


def edit(root, file, change, version=1, scenario='test_world'):
    path = root / scenario / str(version) / (file + '.json')
    data = json.loads(path.read_text(encoding='utf-8'))
    change(data)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')


def new_version(root, version=2):
    shutil.copytree(root / 'test_world' / '1', root / 'test_world' / str(version))
    edit(root, 'world', lambda x: x.update(scenario_version=version), version)


def create(client, world='test_world'):
    r = client.post('/api/sessions', json={'world_id': world})
    assert r.status_code == 201, r.text
    body = r.json()
    return body['state'], {'Authorization': 'Bearer ' + body['session_token']}


def get(client, state, auth):
    return client.get('/api/sessions/' + state['session_id'], headers=auth)


def turn(client, state, auth):
    return client.post('/api/sessions/' + state['session_id'] + '/turns', headers=auth,
                       json={'request_id': 'stage5_1', 'expected_state_version': 0, 'message': '안녕?'})


def test_initial_state_from_json(root):
    edit(root, 'characters', lambda x: x[0].update(initial_affection=17, initial_trust=26))
    state = ScenarioRegistry(root).initial_state('test_world')
    assert state.relationships['character_01'].affection == 17
    assert state.relationships['character_01'].trust == 26
    assert state.story.active_event_id == 'event_01'
    assert len(state.story.event_status) == 4
    assert state.story.event_status['event_03'] == 'LOCKED'
    assert len(state.scenario_digest) == 64


def test_latest_version_and_old_session_survive_restart(root, tmp_path):
    db = tmp_path / 'game.db'
    with TestClient(create_app(db, root)) as client:
        old, auth = create(client)
        assert old['scenario_version'] == 1
    new_version(root, 2)
    new_version(root, 10)  # versions sort numerically, not lexically
    edit(root, 'characters', lambda x: x[0].update(initial_affection=22), 10)
    with TestClient(create_app(db, root)) as client:
        new, _ = create(client)
        assert new['scenario_version'] == 10
        assert new['relationships']['character_01']['affection'] == 22
        assert get(client, old, auth).json() == old
        assert turn(client, old, auth).status_code == 200
        restored = get(client, old, auth).json()
        assert restored['scenario_version'] == 1 and restored['state_version'] == 1
        assert restored['relationships']['character_01']['affection'] == 50


def test_multiple_scenarios(root, tmp_path):
    shutil.copytree(root / 'test_world' / '1', root / 'second_world' / '1')
    edit(root, 'world', lambda x: x.update(scenario_id='second_world'), scenario='second_world')
    with TestClient(create_app(tmp_path / 'game.db', root)) as client:
        second, _ = create(client, 'second_world')
        assert second['world_id'] == 'second_world'
        assert client.post('/api/sessions', json={'world_id': '../test_world'}).status_code == 404


def test_add_event_location_character_without_code_change(root, tmp_path):
    def new_char(x):
        x.append(x[0] | {'character_id': 'character_02', 'name': '시험용 친구'})
    edit(root, 'characters', new_char)
    def new_location(x):
        x[0]['neighbors'].append('location_04')
        x.append(x[0] | {'location_id': 'location_04', 'name': '공원', 'neighbors': ['location_01'], 'allowed_characters': ['character_02']})
    edit(root, 'locations', new_location)
    def new_event(x):
        x.append(x[0] | {'event_id': 'event_05', 'character_id': 'character_02', 'allowed_locations': ['location_04'], 'prerequisites': ['event_01']})
    edit(root, 'events', new_event)
    with TestClient(create_app(tmp_path / 'game.db', root)) as client:
        state, _ = create(client)
        assert state['story']['event_status']['event_05'] == 'LOCKED'
        assert 'character_02' in state['relationships']


@pytest.mark.parametrize('file,change', [
    ('world', lambda x: x.update(schema_version=2)),
    ('world', lambda x: x.update(scenario_version=2)),
    ('world', lambda x: x.update(initial_location_id='missing')),
    ('characters', lambda x: x.append(x[0])),
    ('characters', lambda x: x[0].update(initial_affection=101)),
    ('characters', lambda x: x[0]['speech_style'].pop('FRIENDS')),
    ('locations', lambda x: x[0]['neighbors'].append('missing')),
    ('locations', lambda x: [l.update(neighbors=[]) for l in x]),
    ('events', lambda x: x[1].update(prerequisites=['missing'])),
    ('events', lambda x: x[1].update(prerequisites=['event_03'])),
    ('events', lambda x: x[2]['trigger_conditions']['event_outcomes'][0].update(outcome_id='missing')),
    ('events', lambda x: x[0].update(repeatable=True)),
    ('events', lambda x: x[0].update(allowed_locations=['location_02'])),
    ('endings', lambda x: x[0]['conditions']['relationships'][0].update(statuses=['DATING'])),
    ('endings', lambda x: x.pop()),
])
def test_bad_config_rejected(root, file, change):
    edit(root, file, change)
    with pytest.raises(ScenarioConfigError):
        ScenarioRegistry(root)


def test_missing_file_or_duplicate_json_keys(root):
    path = root / 'test_world' / '1' / 'world.json'
    path.write_text('{"schema_version":1,"schema_version":1}', encoding='utf-8')
    with pytest.raises(ScenarioConfigError, match='duplicate JSON key'):
        ScenarioRegistry(root)
    path.unlink()
    with pytest.raises(ScenarioConfigError):
        ScenarioRegistry(root)


def test_startup_rejects_invalid_config(root, tmp_path):
    edit(root, 'world', lambda x: x.update(initial_event_id='missing'))
    with pytest.raises(ScenarioConfigError):
        with TestClient(create_app(tmp_path / 'game.db', root)):
            pass


@pytest.mark.parametrize('change', ['remove', 'edit'])
def test_old_version_missing_or_changed_fails_closed(root, tmp_path, change):
    db = tmp_path / 'game.db'
    with TestClient(create_app(db, root)) as client:
        state, auth = create(client)
    new_version(root)
    if change == 'remove':
        shutil.rmtree(root / 'test_world' / '1')
    else:
        edit(root, 'world', lambda x: x.update(title='modified'))
    with TestClient(create_app(db, root)) as client:
        for r in [get(client, state, auth), turn(client, state, auth)]:
            assert r.status_code == 409 and r.json()['detail']['code'] == 'SCENARIO_UNAVAILABLE'
        assert client.app.state.game_store.get_state(state['session_id'], auth['Authorization'][7:]).state_version == 0
        assert create(client)[0]['scenario_version'] == 2


def test_registry_returns_independent_copy(root):
    registry = ScenarioRegistry(root)
    registry.get('test_world').world.title = 'changed'
    assert registry.get('test_world').world.title != 'changed'


def test_legacy_stage3_save(root, tmp_path):
    db = tmp_path / 'legacy.db'
    store = GameStore(db)
    state, token = store.create_session(legacy_initial())
    raw = state.model_dump(exclude={'scenario_version', 'scenario_digest'})
    with store.write() as conn:
        conn.execute('UPDATE game_sessions SET state_json=? WHERE session_id=?', (json.dumps(raw), state.session_id))
    with TestClient(create_app(db, root)) as client:
        auth = {'Authorization': 'Bearer ' + token}
        r = get(client, raw, auth)
        assert r.status_code == 200
        assert r.json()['scenario_version'] == 1 and r.json()['scenario_digest'] is None
        assert turn(client, raw, auth).status_code == 200


def test_store_rejects_version_mutation(root, tmp_path):
    store = GameStore(tmp_path / 'game.db')
    state, token = store.create_session(ScenarioRegistry(root).initial_state('test_world'))
    request = TurnRequest(request_id='one', expected_state_version=0, message='안녕')
    for change in [{'scenario_version': 2}, {'scenario_digest': 'a' * 64}]:
        invalid = state.model_copy(update={'state_version': 1} | change)
        with pytest.raises(ValueError):
            store.commit_turn(state.session_id, token, request, invalid,
                              ChatMessage(speaker='CHARACTER', character_id=state.scene.character_id, content='안녕'))
    assert store.get_state(state.session_id, token) == state
