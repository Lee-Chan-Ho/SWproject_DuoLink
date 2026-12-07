from fastapi.testclient import TestClient

from app.main import create_app
from app.media_api.schemas import RegisterScope
from validation_support import FakeVerifier, grant, settings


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
