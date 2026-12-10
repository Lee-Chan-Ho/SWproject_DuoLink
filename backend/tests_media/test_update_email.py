import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest


def sender_module():
    spec = importlib.util.spec_from_file_location('send_update_email', Path(__file__).resolve().parents[2] / 'tools/send_update_email.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize('verified,active,subscribed,email_match,eligible', [
    (True, True, True, True, True),
    (False, True, True, True, False),
    (True, False, True, True, False),
    (True, True, False, True, False),
    (True, True, True, False, False),
])
def test_sender_rechecks_consent_and_current_verified_email(monkeypatch, verified, active, subscribed, email_match, eligible):
    sender = sender_module()
    email = 'current@example.invalid'
    monkeypatch.setattr(sender.auth, 'get_user', lambda uid, **kwargs: SimpleNamespace(disabled=False, email_verified=verified, email=email))
    documents = {'accountBindings': {'status': 'ACTIVE' if active else 'DISABLED'}}
    if subscribed:
        documents['updateSubscriptions'] = {'active': True, 'email': email if email_match else 'old@example.invalid'}

    def collection(name):
        return SimpleNamespace(document=lambda uid: SimpleNamespace(get=lambda **kwargs: SimpleNamespace(
            exists=name in documents, to_dict=lambda: documents.get(name),
        )))

    gateway = SimpleNamespace(app=object(), db=SimpleNamespace(collection=collection))
    assert sender.recipient(gateway, 'test_uid') == (email if eligible else None)
