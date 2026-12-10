from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from app.main import create_app
from app.media_bootstrap import Settings
from app.media_api.firebase_accounts import VerifiedFirebaseIdentity
from app.media_api import firebase_signup as signup


def test_signup_requires_current_consent_and_only_accepts_verified_uid(tmp_path, monkeypatch):
    app = create_app(tmp_path / 'game.sqlite3', media_settings=Settings(tmp_path / 'api.sqlite'))
    verified = AsyncMock(return_value=VerifiedFirebaseIdentity('firebase_uid', 9999999999, 'password', 'user@example.invalid'))
    gateway = SimpleNamespace(verify_identity=verified)
    calls = []
    monkeypatch.setattr(signup, 'bind_signup', lambda server, uid, email: calls.append((server, uid, email)) or 'registered')
    root = '/api/auth/signup'
    body = {'policy_version': signup.POLICY_VERSION, 'accepted': True}
    headers = {'Authorization': 'Bearer provided-id-token', 'Origin': 'http://testserver'}
    with TestClient(app) as client:
        assert client.get(root + '/policy').json() == {'enabled': False}
        assert client.post(root, headers=headers, json=body).status_code == 503
        app.state.signup_gateway = gateway
        policy = client.get(root + '/policy')
        assert policy.json()['notice'] == signup.POLICY_NOTICE
        assert 'no-store' in policy.headers['Cache-Control']
        assert client.post(root, headers={**headers, 'Origin': 'http://other.invalid'}, json=body).status_code == 403
        assert client.post(root, headers=headers, json={**body, 'accepted': False}).status_code == 422
        assert client.post(root, headers=headers, json={**body, 'accepted': False, 'updates_accepted': True}).status_code == 422
        assert client.post(root, headers=headers, json={'policy_version': signup.POLICY_VERSION, 'updates_accepted': True}).status_code == 422
        assert client.post(root, headers=headers, json={**body, 'policy_version': 'old'}).status_code == 409
        assert client.post(root, headers=headers, json={**body, 'role': 'ADMIN'}).status_code == 422
        assert client.post(root, headers={'Origin': headers['Origin']}, json=body).status_code == 401
        assert not calls
        assert client.post(root, headers=headers, json=body).json() == {'status': 'registered'}
        verified.assert_awaited_once_with('provided-id-token')
        assert calls == [(gateway, 'firebase_uid', None)]
        assert client.post(root, headers=headers, json={**body, 'updates_accepted': True}).status_code == 200
        assert calls[-1] == (gateway, 'firebase_uid', 'user@example.invalid')


def test_firestore_signup_writes_user_scope_and_consent_once(repository, monkeypatch):
    documents = {}
    commits = []

    class Document:
        def __init__(self, collection, key):
            self.path = (collection, key)

        def get(self, *, transaction):
            value = documents.get(self.path)
            return SimpleNamespace(exists=value is not None, to_dict=lambda: value)

    class Transaction:
        def __init__(self):
            self.pending = {}

        def create(self, reference, value):
            assert reference.path not in documents
            self.pending[reference.path] = value

    def transactional(callback):
        def commit(transaction):
            status = callback(transaction)
            if transaction.pending:
                documents.update(transaction.pending)
                commits.append(set(transaction.pending))
            return status
        return commit

    db = SimpleNamespace(collection=lambda name: SimpleNamespace(document=lambda key: Document(name, key)),
                         transaction=lambda **kwargs: Transaction())
    monkeypatch.setattr(signup, 'transactional', transactional)
    gateway = SimpleNamespace(db=db, repository=repository)
    uid = 'firebase_uid'
    assert signup.bind_signup(gateway, uid) == 'registered'
    assert len(commits) == 1 and len(commits[0]) == 3
    binding = documents['accountBindings', uid]
    assert binding['role'] == 'USER'
    assert documents['ownerScopes', binding['owner_scope_id']]['principal_id'] == uid
    assert documents['signupConsents', uid] == {'schema_version': 1, 'uid': uid, 'policy_version': signup.POLICY_VERSION,
                                               'accepted': True, 'agreed_at': signup.firestore.SERVER_TIMESTAMP}
    assert signup.bind_signup(gateway, uid) == 'already_registered'
    assert len(commits) == 1
    binding['role'] = 'ADMIN'
    assert signup.bind_signup(gateway, uid) == 'already_registered'
    assert binding['role'] == 'ADMIN' and len(commits) == 1
    assert ('updateSubscriptions', uid) not in documents
    opted_in = 'opted_in_uid'
    assert signup.bind_signup(gateway, opted_in, 'subscriber@example.invalid') == 'registered'
    assert len(commits[-1]) == 4
    assert documents['updateSubscriptions', opted_in] == {
        'email': 'subscriber@example.invalid', 'policy_version': signup.POLICY_VERSION,
        'active': True, 'agreed_at': signup.firestore.SERVER_TIMESTAMP,
    }
