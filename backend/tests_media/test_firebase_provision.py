import hashlib
from types import SimpleNamespace
import pytest
from firebase_admin import auth
from app.media_api.firebase_provision import provision
from app.media_api.schemas import RegisterScope
from app.image_manager.repository import RepositoryError


def gateway(repository):
    ref=SimpleNamespace(get=lambda **kwargs:SimpleNamespace(exists=False))
    return SimpleNamespace(repository=repository,app=object(),db=SimpleNamespace(collection=lambda name:SimpleNamespace(document=lambda uid:ref)))


def test_provision_is_dry_run_by_default_and_never_creates_passwords(repository,monkeypatch):
    monkeypatch.setattr(auth,'get_user',lambda uid,**kwargs:SimpleNamespace(disabled=False))
    result=provision(gateway(repository),'firebase_test_uid','ADMIN')
    assert result['status']=='DRY_RUN' and result['remote_writes']==0
    assert 'password' not in result and result['role']=='ADMIN'


def test_explicit_apply_cannot_revive_a_deleted_local_scope(repository,monkeypatch):
    uid='firebase_test_uid';scope='scope_fb_'+hashlib.sha256(uid.encode()).hexdigest()[:32]
    repository.register_scope(RegisterScope(scope_id=scope,kind='USER',principal_id=uid))
    repository.delete_scope(scope,'firebase_deleted')
    monkeypatch.setattr(auth,'get_user',lambda uid,**kwargs:SimpleNamespace(disabled=False))
    with pytest.raises(RepositoryError,match='ACCOUNT_SCOPE_REVOKED'):provision(gateway(repository),uid,'USER',apply=True)
