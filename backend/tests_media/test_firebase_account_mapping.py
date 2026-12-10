import asyncio
import time
import pytest
from pydantic import ValidationError
from starlette.requests import Request
from app.image_manager.repository import RepositoryError
from app.media_api.firebase_accounts import FirebaseAccountBinding,FirebaseSessionVerifier,VerifiedFirebaseIdentity


def request(token='verified-test-token'):
    return Request({'type':'http','method':'GET','path':'/api/assets','headers':[(b'authorization',('Bearer '+token).encode()),(b'x-role',b'ADMIN')],'query_string':b''})


@pytest.mark.parametrize('role,admin,review',[('USER',False,False),('REVIEWER',False,True),('ADMIN',True,True)])
def test_mapping_uses_server_binding_instead_of_client_role(role,admin,review):
    async def identity(token):
        assert token=='verified-test-token';return VerifiedFirebaseIdentity('firebase_uid_a',time.time()+3600)
    async def load(uid):return FirebaseAccountBinding(uid=uid,role=role,status='ACTIVE',owner_scope_id='scope_a',owner_epoch=1,auth_epoch=0)
    result=asyncio.run(FirebaseSessionVerifier(verify_identity=identity,load_binding=load).verify(request()))
    assert ('media:admin' in result.capabilities)==admin
    assert ('media:review' in result.capabilities)==review
    assert result.principal_id=='firebase_uid_a' and result.owner_scope=='scope_a'


@pytest.mark.parametrize('status',['PROVISIONING','DISABLED','DELETE_PENDING'])
def test_nonactive_bindings_cannot_sign_in_to_media(status):
    async def identity(token):return VerifiedFirebaseIdentity('uid_a',time.time()+3600)
    async def load(uid):return FirebaseAccountBinding(uid=uid,role='ADMIN',status=status,owner_scope_id='scope_a',owner_epoch=1,auth_epoch=0)
    with pytest.raises(RepositoryError,match='ACCOUNT_NOT_ACTIVE'):asyncio.run(FirebaseSessionVerifier(verify_identity=identity,load_binding=load).verify(request()))


def test_binding_has_no_password_fields_and_uid_must_match():
    with pytest.raises(ValidationError):FirebaseAccountBinding(uid='uid_a',owner_scope_id='scope_a',owner_epoch=1,auth_epoch=0,password='not-allowed')
    async def identity(token):return VerifiedFirebaseIdentity('uid_a',time.time()+3600)
    async def load(uid):return FirebaseAccountBinding(uid='different_uid',status='ACTIVE',owner_scope_id='scope_a',owner_epoch=1,auth_epoch=0)
    with pytest.raises(RepositoryError):asyncio.run(FirebaseSessionVerifier(verify_identity=identity,load_binding=load).verify(request()))
