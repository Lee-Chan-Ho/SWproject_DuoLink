import asyncio
from types import SimpleNamespace
import pytest
from firebase_admin import auth
from google.api_core.exceptions import PermissionDenied
from google.rpc.error_details_pb2 import ErrorInfo
from app.image_manager.repository import RepositoryError
from app.media_api.firebase_gateway import FirebaseGateway,cloud_failure
from app.media_api.firebase_accounts import FirebaseAccountBinding


def test_sdk_verifies_revocation_and_returns_only_identity(monkeypatch):
    gateway=FirebaseGateway.__new__(FirebaseGateway);gateway.app=object();calls=[]
    def verify(token,**kwargs):calls.append(kwargs);return {'uid':'fb_user','exp':2000000000,'admin':True}
    monkeypatch.setattr(auth,'verify_id_token',verify)
    result=asyncio.run(gateway.verify_identity('opaque-test-token'))
    assert result.uid=='fb_user' and not hasattr(result,'admin') and calls[0]['check_revoked'] is True
    assert calls[0]['clock_skew_seconds']==30
    def invalid(*args,**kwargs):raise auth.InvalidIdTokenError('invalid')
    monkeypatch.setattr(auth,'verify_id_token',invalid)
    with pytest.raises(RepositoryError,match='UNAUTHORIZED'):asyncio.run(gateway.verify_identity('invalid-test-token'))


def test_scope_mirror_requires_remote_identity_and_never_revives_local_delete(repository):
    gateway=FirebaseGateway.__new__(FirebaseGateway);gateway.repository=repository
    binding=FirebaseAccountBinding(uid='fb_user',role='USER',status='ACTIVE',owner_scope_id='scope_fb_user',owner_epoch=1,auth_epoch=0)
    remote={'scope_id':'scope_fb_user','principal_id':'fb_user','status':'ACTIVE','lifecycle_epoch':1,'auth_epoch':0}
    with pytest.raises(RepositoryError):gateway._mirror_scope(binding,{**remote,'principal_id':'someone_else'})
    gateway._mirror_scope(binding,remote)
    with repository.connection() as con:assert repository.scope(con,'scope_fb_user')['principal_id']=='fb_user'
    repository.delete_scope('scope_fb_user','firebase_delete')
    with pytest.raises(RepositoryError,match='REVOKED'):gateway._mirror_scope(binding,remote)


def test_disabled_binding_does_not_create_scope_and_unknown_uid_stays_unbound(repository):
    gateway=FirebaseGateway.__new__(FirebaseGateway);gateway.repository=repository
    value=FirebaseAccountBinding(uid='fb_user',role='ADMIN',status='DISABLED',owner_scope_id='scope_fb_user',owner_epoch=1,auth_epoch=0).model_dump()
    class Document:
        def __init__(self,key):self.key=key
        def get(self,**kwargs):return SimpleNamespace(exists=self.key=='fb_user',to_dict=lambda:value)
    gateway.db=SimpleNamespace(collection=lambda name:SimpleNamespace(document=lambda key:Document(key)))
    assert gateway._load_binding('unknown') is None
    assert gateway._load_binding('fb_user').status=='DISABLED'
    with repository.connection() as con:assert con.execute("SELECT count(*) FROM scopes WHERE scope_id='scope_fb_user'").fetchone()[0]==0


def test_service_disabled_is_actionable_without_returning_raw_error():
    error=PermissionDenied('not enabled',details=[ErrorInfo(reason='SERVICE_DISABLED',metadata={'service':'firestore.googleapis.com'})])
    assert cloud_failure(error).code=='FIRESTORE_API_DISABLED'


@pytest.mark.parametrize('existing_scope',[False,True])
def test_deletion_journal_blocks_both_new_and_existing_scope_mirror(repository,existing_scope):
    from app.image_manager.storage_schema import SCHEMA
    gateway=FirebaseGateway.__new__(FirebaseGateway);gateway.repository=repository
    binding=FirebaseAccountBinding(uid='fb_user',role='USER',status='ACTIVE',owner_scope_id='scope_fb_user',owner_epoch=1,auth_epoch=0)
    remote={'scope_id':'scope_fb_user','principal_id':'fb_user','status':'ACTIVE','lifecycle_epoch':1,'auth_epoch':0}
    if existing_scope:gateway._mirror_scope(binding,remote)
    with repository.connection() as con:
        con.executescript(SCHEMA)
        con.execute("INSERT INTO storage_deletions VALUES('scope_fb_user','deleted_scope',2,'COMPLETE','audit/deleted',0,NULL)")
    with pytest.raises(RepositoryError,match='ACCOUNT_SCOPE_REVOKED') as failure:
        gateway._mirror_scope(binding.model_copy(update={'auth_epoch':1}),{**remote,'auth_epoch':1})
    assert failure.value.status==403
    with repository.connection() as con:
        rows=con.execute("SELECT auth_epoch FROM scopes WHERE scope_id='scope_fb_user'").fetchall()
        assert len(rows)==int(existing_scope)
        assert not rows or rows[0]['auth_epoch']==0
