from dataclasses import replace
from fastapi.testclient import TestClient

from app.main import create_app
from app.image_manager.generation_models import ComposeRequest
from app.media_api.schemas import CommitEvent, RegisterScope
from app.workers.generation import GenerationWorker
from app.schemas.game import ChatMessage
from final_story_support import PlannedProvider
from validation_support import FakeComfy, FakeVerifier, compose_body, grant, settings, snapshot


def test_account_game_requires_identity_and_never_serves_another_users_save(tmp_path):
    alice = {'Authorization': 'Bearer fixture-alice'}
    bob = {'Authorization': 'Bearer fixture-bob'}
    caps = frozenset({'media:read'})
    identity = FakeVerifier({alice['Authorization']: grant('alice', 'scope_alice', caps),
                             bob['Authorization']: grant('bob', 'scope_bob', caps)})
    app = create_app(tmp_path/'game.sqlite3', media_settings=settings(tmp_path),
                     session_verifier=identity, enable_final_api=True, firebase_game_accounts=True)
    profile = {'world_id': 'duolink_final', 'profile': {'name': '테스트'}}
    with TestClient(app) as client:
        for uid in ('alice', 'bob'):
            app.state.repository.register_scope(RegisterScope(scope_id=f'scope_{uid}', kind='USER', principal_id=uid))
        for url in ('/api/auth/session', '/api/account/game/latest'):
            assert client.get(url).status_code == 401
        account_voice = '/api/account/game/voice'
        assert client.get(account_voice).status_code == 401
        assert client.get(account_voice, headers=alice).json() == {'available': False}
        assert client.post('/api/sessions', json=profile).status_code == 401
        assert client.get('/api/auth/session', headers=alice).json()['uid'] == 'alice'
        assert client.get('/api/account/game/latest', headers=alice).json() == {'session_id': None}
        created = client.post('/api/sessions', headers=alice, json=profile)
        assert created.status_code == 201
        session_id = created.json()['state']['session_id']
        placeholder = {'Authorization': 'Bearer ' + created.json()['session_token']}
        assert client.get('/api/account/game/latest', headers=alice).json() == {'session_id': session_id}
        assert client.get('/api/account/game/latest', headers=bob).json() == {'session_id': None}
        root = '/api/sessions/' + session_id
        for url in (root, root + '/final', root + '/messages', root + '/final/voice', root + '/final/artwork/unknown'):
            assert client.get(url).status_code == 401
            assert client.get(url, headers=bob).status_code == 404
            assert client.get(url, headers=placeholder).status_code == 401
        assert client.get(root + '/final', headers=alice).json()['profile']['name'] == '테스트'
        edit = {'request_id': 'profile_edit', 'expected_state_version': 0, 'profile': {'name': '변경'}}
        assert client.post(root + '/profile', headers=bob, json=edit).status_code == 404
        assert client.post(root + '/profile', headers=alice, json=edit).status_code == 200
        assert client.get(root + '/final', headers=alice).json()['profile']['name'] == '변경'

    legacy = create_app(tmp_path/'game.sqlite3', media_settings=settings(tmp_path), enable_final_api=True)
    with TestClient(legacy) as client:
        assert client.get(root, headers=placeholder).status_code == 404
        assert client.get('/api/account/game/latest').status_code == 404


def test_current_scene_returns_private_worker_result_without_promoting_it(tmp_path, monkeypatch):
    alice = {'Authorization': 'Bearer fixture-alice'}
    bob = {'Authorization': 'Bearer fixture-bob'}
    caps = frozenset({'media:read'})
    verifier = FakeVerifier({alice['Authorization']: grant('alice', 'scope_alice', caps),
                             bob['Authorization']: grant('bob', 'scope_bob', caps)})
    app = create_app(tmp_path/'game.sqlite3', media_settings=settings(tmp_path), session_verifier=verifier,
                     enable_final_api=True, firebase_game_accounts=True)
    fallback = b'authored background fixture'

    class Catalog:
        def items(self): return {'loc_classroom': {}}
        def image(self, item): return fallback

    monkeypatch.setattr('app.api.final_sessions.configured_artwork', Catalog)
    profile = {'world_id': 'duolink_final', 'profile': {'name': '테스트'}}
    with TestClient(app) as client:
        repository = app.state.repository
        for uid in ('alice', 'bob'):
            repository.register_scope(RegisterScope(scope_id=f'scope_{uid}', kind='USER', principal_id=uid))
        session_id = client.post('/api/sessions', headers=alice, json=profile).json()['state']['session_id']
        root = f'/api/sessions/{session_id}'
        first_edit = {'request_id': 'setup_art_context', 'expected_state_version': 0, 'profile': {'name': '첫 이름'}}
        assert client.post(root + '/profile', headers=alice, json=first_edit).status_code == 200
        scene = client.get(root + '/final', headers=alice).json()['scene_mapping']
        key = dict(session_id=session_id, state_version=scene['state_version'], scene_id='classroom',
                   scene_revision=scene['scene_revision'])
        composition = compose_body(snapshot())
        composition.update(owner_scope='scope_alice')
        composition['body'].update(key)
        composition['scene'].update(key, location_id=scene['location_id'], time_of_day=scene['time_of_day'],
                                    event_id=scene['event_id'], ending_id=scene['ending_id'], generation_allowed=True)
        prepared = app.state.composer.prepare(ComposeRequest.model_validate(composition))
        request, candidate = prepared['request'], prepared['prepared']
        event = CommitEvent(**key, context_id=scene['context_id'], commit_event_id='final_art_fixture',
                            candidate_id=candidate.candidate_id, payload_hash=candidate.payload_hash,
                            owner_scope='scope_alice', owner_epoch=1, generation_intents=request.generation_intents)
        url = root + '/final/artwork/' + scene['context_id']
        assert client.get(url, headers=alice).json() == {'slots': {'background': 'loc_classroom'}}
        repository.receive_commit(event)
        assert client.get(url, headers=alice).json()['pending'] is True
        queue = app.state.generation_queue
        job_id, = queue.synchronize(context_id=event.context_id)
        comfy = FakeComfy()
        worker = GenerationWorker(queue, app.state.composer.registry, app.state.assets, comfy)
        assert worker.tick() == 'RUNNING'
        assert worker.tick() == 'REVIEW_PENDING'
        manifest = client.get(url, headers=alice).json()
        assert 'pending' not in manifest and manifest['slots']['background'].startswith('local:')
        image_url = url + '?slot=background'
        assert client.get(image_url, headers=alice).content == comfy.data
        assert client.get(image_url, headers=bob).status_code == 404
        with repository.connection() as connection:
            asset = connection.execute('SELECT * FROM media_assets WHERE job_id=?', (job_id,)).fetchone()
            assert (asset['quality_status'], asset['visibility'], asset['reuse_scope']) == ('REVIEW_PENDING', 'PRIVATE', 'NONE')
        app.state.assets._path(asset['file_path']).write_bytes(b'corrupt')
        assert client.get(image_url, headers=alice).content == fallback
        app.state.assets._path(asset['file_path']).write_bytes(comfy.data)
        edit = {'request_id': 'move_art_context', 'expected_state_version': scene['state_version'], 'profile': {'name': '새 이름'}}
        assert client.post(root + '/profile', headers=alice, json=edit).status_code == 200
        assert client.get(image_url, headers=alice).status_code == 409
        next_scene = client.get(root + '/final', headers=alice).json()['scene_mapping']
        assert next_scene['scene_revision'] == scene['scene_revision']
        next_url = root + '/final/artwork/' + next_scene['context_id'] + '?slot=background'
        assert client.get(next_url, headers=alice).content == comfy.data
        queue.cancel(job_id, 'scope_alice', 1)
        assert client.get(next_url, headers=alice).content == fallback


def test_confirmed_new_final_scene_queues_a_private_comfy_background(tmp_path, monkeypatch):
    headers = {'Authorization': 'Bearer fixture-alice'}
    verifier = FakeVerifier({headers['Authorization']: grant('alice', 'scope_alice', frozenset({'media:read'}))})
    monkeypatch.setattr('app.media_bootstrap.start_final_worker', lambda *_: None)
    app = create_app(tmp_path/'game.sqlite3',
                     media_settings=replace(settings(tmp_path), final_comfy_models=tmp_path/'models'),
                     story_mode='director', provider=PlannedProvider(), session_verifier=verifier,
                     enable_final_api=True, firebase_game_accounts=True)

    def confirmed_transition(_processor, previous, body, _bundle, _history, _memories):
        current = previous.model_copy(deep=True)
        current.state_version += 1
        if body.request_id == 'confirm_scene':
            current.scene.revision += 1
            current.scene.location_id = 'loc_campus'
            current.story.event_status['event_01_first_meeting'] = 'COMPLETED'
            current.story.event_results['event_01_first_meeting'] = 'good_impression'
            current.story.active_event_id = 'event_02_team_agreement'
            current.story.event_status['event_02_team_agreement'] = 'ACTIVE'
        return current, ChatMessage(speaker='CHARACTER', character_id='character_01', content='좋아요.'), []

    monkeypatch.setattr('app.services.final_turn.FinalTurnProcessor.process', confirmed_transition)
    with TestClient(app) as client:
        app.state.repository.register_scope(RegisterScope(scope_id='scope_alice', kind='USER', principal_id='alice'))
        created = client.post('/api/sessions', headers=headers, json={'world_id':'duolink_final', 'profile':{'name':'테스트'}})
        root = '/api/sessions/' + created.json()['state']['session_id']
        assert not client.get(root+'/final', headers=headers).json()['scene_mapping']['generation_allowed']
        body = {'request_id':'confirm_scene', 'expected_state_version':0, 'message':'캠퍼스로 이동해요.'}
        assert client.post(root+'/turns', headers=headers, json=body).status_code == 200
        assert client.post(root+'/turns', headers=headers, json=body).status_code == 200
        assert client.post(root+'/turns', headers=headers, json={
            'request_id':'same_scene', 'expected_state_version':1, 'message':'오늘은 날이 좋네요.',
        }).status_code == 200
        scene = client.get(root+'/final', headers=headers).json()['scene_mapping']
        assert scene['generation_allowed']
        url = root + '/final/artwork/' + scene['context_id']
        assert client.get(url, headers=headers).json() == {'slots':{}, 'pending':True}
        comfy = FakeComfy()
        worker = GenerationWorker(app.state.generation_queue, app.state.composer.registry, app.state.assets, comfy)
        assert worker.step() == 'RUNNING'
        assert worker.step() == 'REVIEW_PENDING'
        assert worker.step() == 'IDLE'
        assert len(comfy.submissions) == 1
        manifest = client.get(url, headers=headers).json()
        assert 'pending' not in manifest and manifest['slots']['background'].startswith('local:')
        assert client.get(url+'?slot=background', headers=headers).content == comfy.data
