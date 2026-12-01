"""Server-injected session verifier boundary. No B credentials or roles are guessed."""
from dataclasses import dataclass
import math
import time
from typing import Protocol
from fastapi import Request
from app.image_manager.repository import RepositoryError


@dataclass(frozen=True)
class VerifiedSession:
    principal_id:str
    auth_epoch:int
    owner_scope:str
    owner_epoch:int
    expires_at:float
    capabilities:frozenset[str]=frozenset()


class SessionVerifier(Protocol):
    async def verify(self,request:Request)->VerifiedSession:...


class MediaAccess:
    def __init__(self,repository,verifier:SessionVerifier|None):self.repository,self.verifier=repository,verifier

    async def session(self,request:Request,*,capability:str|None=None):
        if self.verifier is None:raise RepositoryError('SESSION_AUTH_NOT_CONFIGURED',503)
        actor=await self.verifier.verify(request)
        if not isinstance(actor,VerifiedSession):raise RepositoryError('UNAUTHORIZED',401)
        if not math.isfinite(actor.expires_at) or actor.expires_at<=time.time():raise RepositoryError('SESSION_EXPIRED',401)
        with self.repository.connection() as con:
            scope=self.repository.scope(con,actor.owner_scope,epoch=actor.owner_epoch)
            if scope['principal_id']!=actor.principal_id or scope['auth_epoch']!=actor.auth_epoch:raise RepositoryError('SESSION_REVOKED',401)
        if capability and capability not in actor.capabilities:raise RepositoryError('CAPABILITY_REQUIRED',403)
        # A caller never chooses their scope through a browser request.
        if any(key in request.query_params for key in ('owner_scope','owner_epoch','role','principal_id')):raise RepositoryError('IDENTITY_OVERRIDE_FORBIDDEN',403)
        return actor
