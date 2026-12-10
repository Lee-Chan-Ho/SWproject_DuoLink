"""Firebase account mapping seam. SDK token verification/storage must be injected by the server.

This module does not verify JWT signatures by itself, create Firebase users,
store passwords, or enable the mock login as production authentication.
"""
from dataclasses import dataclass
from typing import Annotated,Awaitable,Callable,Literal
from fastapi import Request
from pydantic import Field,field_validator
from app.media_api.schemas import ContractModel,Identifier
from app.media_api.access import VerifiedSession
from app.image_manager.repository import RepositoryError


AccountRole=Literal['USER','REVIEWER','ADMIN']
ROLE_CAPABILITIES={
    'USER':frozenset({'media:read'}),
    'REVIEWER':frozenset({'media:read','media:review'}),
    'ADMIN':frozenset({'media:read','media:review','media:admin'}),
}


class FirebaseAccountBinding(ContractModel):
    schema_version:Literal[1]=1
    uid:Annotated[str,Field(min_length=1,max_length=128)]
    role:AccountRole='USER'
    status:Literal['PROVISIONING','ACTIVE','DISABLED','DELETE_PENDING']='PROVISIONING'
    owner_scope_id:Identifier
    owner_epoch:Annotated[int,Field(ge=1)]
    auth_epoch:Annotated[int,Field(ge=0)]
    version:Annotated[int,Field(ge=1)]=1

    @field_validator('uid')
    @classmethod
    def valid_document_uid(cls,value):
        if '/' in value or '\\' in value or any(ord(char)<32 for char in value):raise ValueError('UID must be a safe document identifier')
        return value


@dataclass(frozen=True)
class VerifiedFirebaseIdentity:
    uid:str
    expires_at:float
    sign_in_provider:str|None=None
    email:str|None=None


class FirebaseSessionVerifier:
    """Map an independently verified Firebase identity + fresh server-only binding.

    verify_identity must use a real Admin SDK verifier (including revocation and
    disabled-account checks). Neither callback may trust a browser role/profile.
    MediaAccess still validates expiry and the current local scope mirror.
    """
    def __init__(self,*,verify_identity:Callable[[str],Awaitable[VerifiedFirebaseIdentity]],
        load_binding:Callable[[str],Awaitable[FirebaseAccountBinding|None]]):
        self.verify_identity,self.load_binding=verify_identity,load_binding

    async def verify(self,request:Request)->VerifiedSession:
        header=request.headers.get('authorization','')
        if not header.startswith('Bearer ') or len(header)>16384:raise RepositoryError('UNAUTHORIZED',401)
        token=header[7:]
        if not token or any(char.isspace() for char in token):raise RepositoryError('UNAUTHORIZED',401)
        identity=await self.verify_identity(token)
        if not isinstance(identity,VerifiedFirebaseIdentity):raise RepositoryError('UNAUTHORIZED',401)
        binding=await self.load_binding(identity.uid)
        if not isinstance(binding,FirebaseAccountBinding) or binding.uid!=identity.uid or binding.status!='ACTIVE':raise RepositoryError('ACCOUNT_NOT_ACTIVE',403)
        return VerifiedSession(identity.uid,binding.auth_epoch,binding.owner_scope_id,binding.owner_epoch,identity.expires_at,ROLE_CAPABILITIES[binding.role])
