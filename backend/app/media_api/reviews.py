"""Local operator quality capability, separate from B's internal service credential.

No browser reviewer authentication is inferred here. That verifier remains an integration boundary.
"""
from __future__ import annotations
import json
import hashlib
import time
from typing import Annotated, Literal
from pydantic import Field
from app.media_api.schemas import ContractModel, Identifier
from app.image_manager.repository import RepositoryError, canonical, digest

REVIEW_SCHEMA='''
CREATE TABLE IF NOT EXISTS asset_reviews (
 review_id TEXT PRIMARY KEY, request_hash TEXT NOT NULL, asset_id TEXT NOT NULL REFERENCES media_assets(asset_id),
 actor_id TEXT NOT NULL, action TEXT NOT NULL, decision TEXT NOT NULL, reason TEXT NOT NULL,
 expected_version INTEGER NOT NULL, result_json TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS asset_events (
 event_id TEXT PRIMARY KEY, asset_id TEXT NOT NULL REFERENCES media_assets(asset_id),
 asset_version INTEGER NOT NULL, kind TEXT NOT NULL, payload_json TEXT NOT NULL, created_at REAL NOT NULL,
 UNIQUE(asset_id,asset_version,kind)
);
CREATE TABLE IF NOT EXISTS review_access_audit (
 access_id INTEGER PRIMARY KEY, asset_id TEXT NOT NULL, asset_version INTEGER NOT NULL,
 actor_id TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS review_regeneration_requests (
 request_id TEXT PRIMARY KEY, request_hash TEXT NOT NULL, asset_id TEXT NOT NULL REFERENCES media_assets(asset_id),
 asset_version INTEGER NOT NULL, owner_scope TEXT NOT NULL, owner_epoch INTEGER NOT NULL,
 actor_id TEXT NOT NULL, reason TEXT NOT NULL, status TEXT NOT NULL, created_at REAL NOT NULL
);
'''


class ReviewDecision(ContractModel):
    review_id: Identifier
    asset_id: Identifier
    expected_asset_version: Annotated[int, Field(ge=1)]
    action: Literal['QUALITY','SHARE','BLOCK']
    decision: Literal['APPROVE','REJECT']
    reason: Annotated[str, Field(min_length=1,max_length=2000)]
    checks: dict[str,bool] = Field(default_factory=dict)


class RegenerationRequest(ContractModel):
    request_id: Identifier
    asset_id: Identifier
    expected_asset_version: Annotated[int,Field(ge=1)]
    reason: Annotated[str,Field(min_length=1,max_length=2000)]


class ReviewService:
    def __init__(self, repository, assets, queue, *, clock=time.time):
        self.repository,self.assets,self.queue,self.clock=repository,assets,queue,clock
        with repository.connection() as connection:
            connection.executescript(REVIEW_SCHEMA)
            version=connection.execute('PRAGMA user_version').fetchone()[0]
            connection.execute(f'PRAGMA user_version={max(3,version)}')

    def request_regeneration(self,request:RegenerationRequest,actor_id:str):
        fingerprint=digest({'request':request.model_dump(),'actor_id':actor_id})
        with self.repository.transaction() as con:
            prior=con.execute('SELECT * FROM review_regeneration_requests WHERE request_id=?',(request.request_id,)).fetchone()
            if prior:
                if prior['request_hash']!=fingerprint:raise RepositoryError('REGENERATION_ID_CONFLICT')
                self.repository.scope(con,prior['owner_scope'],epoch=prior['owner_epoch'])
                return {'request_id':prior['request_id'],'status':prior['status'],'generation_started':False}
            asset=con.execute('SELECT * FROM media_assets WHERE asset_id=?',(request.asset_id,)).fetchone()
            if not asset or asset['lifecycle']!='ACTIVE':raise RepositoryError('ASSET_NOT_FOUND',404)
            self.repository.scope(con,asset['owner_scope'],epoch=asset['owner_epoch'])
            if asset['version']!=request.expected_asset_version:raise RepositoryError('ASSET_VERSION_CONFLICT')
            if asset['quality_status'] not in ('REVIEW_PENDING','REJECTED') or not asset['job_id']:raise RepositoryError('REGENERATION_NOT_ELIGIBLE')
            job=self.queue.joined(con,asset['job_id'])
            if job['intent_status']=='CANCELLED' or job['cancel_version']!=job['expected_cancel_version']:raise RepositoryError('JOB_CANCELLED')
            if not request.reason.strip():raise RepositoryError('REVIEW_REASON_REQUIRED',422)
            # A new immutable intent/context needs B agreement. Recording this request
            # never mutates an old intent or starts a GPU worker.
            con.execute('INSERT INTO review_regeneration_requests VALUES(?,?,?,?,?,?,?,?,?,?)',
                (request.request_id,fingerprint,request.asset_id,asset['version'],asset['owner_scope'],asset['owner_epoch'],actor_id,request.reason,'AWAITING_CONTEXT_COMMIT',self.clock()))
            return {'request_id':request.request_id,'status':'AWAITING_CONTEXT_COMMIT','generation_started':False}

    def pending(self):
        with self.repository.connection() as connection:
            return [dict(row) for row in connection.execute('''SELECT a.asset_id,a.version,a.purpose,a.width,a.height,a.mode,a.transparent,
                a.quality_status,i.context_id FROM media_assets a JOIN scopes s ON s.scope_id=a.owner_scope
                LEFT JOIN generation_intents i ON i.job_id=a.job_id WHERE a.quality_status='REVIEW_PENDING' AND a.lifecycle='ACTIVE'
                AND s.status='ACTIVE' AND s.lifecycle_epoch=a.owner_epoch ORDER BY a.asset_id LIMIT 100''')]

    def original(self, asset_id, actor_id):
        with self.repository.connection() as connection:
            row=connection.execute('SELECT * FROM media_assets WHERE asset_id=?',(asset_id,)).fetchone()
            if row is None or row['lifecycle']!='ACTIVE': raise RepositoryError('ASSET_NOT_FOUND',404)
            self.repository.scope(connection,row['owner_scope'],epoch=row['owner_epoch']); row=dict(row)
        path=self.assets._path(row['file_path'])
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=row['sha256']: raise RepositoryError('ASSET_FILE_MISSING_OR_CHANGED')
        with self.repository.transaction() as connection:
            current=connection.execute('SELECT * FROM media_assets WHERE asset_id=?',(asset_id,)).fetchone()
            if current is None: raise RepositoryError('ASSET_NOT_FOUND',404)
            self.repository.scope(connection,current['owner_scope'],epoch=current['owner_epoch'])
            if current['version']!=row['version'] or current['lifecycle']!='ACTIVE': raise RepositoryError('ASSET_VERSION_CONFLICT')
            connection.execute('INSERT INTO review_access_audit(asset_id,asset_version,actor_id,created_at) VALUES(?,?,?,?)',
                (asset_id,row['version'],actor_id,self.clock()))
        return path

    def decide(self, request: ReviewDecision, actor_id: str):
        request_hash=digest({'request':request.model_dump(),'actor_id':actor_id})
        with self.repository.transaction() as connection:
            prior=connection.execute('SELECT * FROM asset_reviews WHERE review_id=?',(request.review_id,)).fetchone()
            if prior:
                if prior['request_hash']!=request_hash: raise RepositoryError('REVIEW_ID_CONFLICT')
                result=json.loads(prior['result_json'])
            else:
                asset=connection.execute('SELECT * FROM media_assets WHERE asset_id=?',(request.asset_id,)).fetchone()
                if asset is None: raise RepositoryError('ASSET_NOT_FOUND',404)
                self.repository.scope(connection,asset['owner_scope'],epoch=asset['owner_epoch'])
                if asset['lifecycle']!='ACTIVE' or asset['version']!=request.expected_asset_version: raise RepositoryError('ASSET_VERSION_CONFLICT')
                if asset['job_id'] and request.decision=='APPROVE' and request.action in ('QUALITY','SHARE'):
                    job=self.queue.joined(connection,asset['job_id'])
                    if job['intent_status']=='CANCELLED' or job['cancel_version']!=job['expected_cancel_version']: raise RepositoryError('JOB_CANCELLED')
                if not request.reason.strip(): raise RepositoryError('REVIEW_REASON_REQUIRED',422)
                quality=asset['quality_status']; shared=asset['share_approved']; reuse=asset['reuse_scope']; life=asset['lifecycle']
                visibility=asset['visibility']
                if request.action=='QUALITY':
                    visibility='PRIVATE'
                    if request.decision=='APPROVE':
                        required={'scene_fit','composition','style'}
                        if asset['purpose'] in ('CHARACTER','CHARACTER_VARIANT'): required|={'appearance','anatomy','alpha'}
                        if not required.issubset(request.checks) or not all(request.checks[key] for key in required):
                            raise RepositoryError('QUALITY_CHECKS_INCOMPLETE',422)
                        quality='ACCEPTED'; reuse='OWNER'
                    else: quality='REJECTED'; reuse='NONE'
                    shared=0
                elif request.action=='SHARE':
                    if request.decision=='APPROVE' and quality!='ACCEPTED': raise RepositoryError('QUALITY_APPROVAL_REQUIRED')
                    shared=int(request.decision=='APPROVE')
                    if not shared: visibility='PRIVATE'
                    reuse='PUBLIC' if visibility=='PUBLIC' and shared else 'OWNER' if quality=='ACCEPTED' else 'NONE'
                    # Sharing review alone never publishes. Owner consent/publication is a later policy operation.
                elif request.action=='BLOCK':
                    if request.decision!='APPROVE': raise RepositoryError('BLOCK_REQUIRES_APPROVE',422)
                    life='BLOCKED'; shared=0; reuse='NONE'; visibility='PRIVATE'
                version=asset['version']+1
                changed=connection.execute('''UPDATE media_assets SET quality_status=?,share_approved=?,reuse_scope=?,visibility=?,lifecycle=?,version=?
                    WHERE asset_id=? AND version=?''',(quality,shared,reuse,visibility,life,version,request.asset_id,request.expected_asset_version)).rowcount
                if changed!=1: raise RepositoryError('ASSET_VERSION_CONFLICT')
                if connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='upload_jobs'").fetchone():
                    if life=='ACTIVE' and quality=='ACCEPTED':
                        connection.execute("INSERT INTO upload_jobs(asset_id,expected_version,owner_epoch,status) VALUES(?,?,?,'QUEUED') ON CONFLICT(asset_id) DO UPDATE SET expected_version=excluded.expected_version,owner_epoch=excluded.owner_epoch,status='QUEUED',attempts=0,next_attempt=0,lease_token=NULL,lease_until=NULL,current_attempt=NULL",
                            (request.asset_id,version,asset['owner_epoch']))
                    else: connection.execute("UPDATE upload_jobs SET status='CANCELLED',lease_token=NULL,lease_until=NULL WHERE asset_id=?",(request.asset_id,))
                    connection.execute('DELETE FROM remote_heads WHERE asset_id=?',(request.asset_id,))
                if life!='ACTIVE' or quality=='REJECTED': self.assets.invalidate_presentations(connection,request.asset_id)
                else: self.assets.invalidate_presentations(connection,request.asset_id,unauthorized_only=True)
                result={'review_id':request.review_id,'asset_id':request.asset_id,'asset_version':version,'quality_status':quality,
                    'share_approved':bool(shared),'visibility':visibility,'reuse_scope':reuse,'lifecycle':life,'presentation':'NOT_APPLIED',
                    'checks':request.checks}
                if asset['job_id'] and request.action=='QUALITY':
                    status='READY' if quality=='ACCEPTED' else 'REJECTED'
                    connection.execute('UPDATE generation_jobs SET status=? WHERE job_id=?',(status,asset['job_id']))
                    connection.execute("UPDATE generation_intents SET status=? WHERE job_id=? AND status!='CANCELLED'",(status,asset['job_id']))
                    if quality=='REJECTED':
                        job=self.queue.joined(connection,asset['job_id']); self.queue._project_pending(connection,job['context_id'],asset['job_id'],add=False)
                connection.execute('INSERT INTO asset_reviews VALUES(?,?,?,?,?,?,?,?,?,?)',(request.review_id,request_hash,request.asset_id,actor_id,
                    request.action,request.decision,request.reason,request.expected_asset_version,canonical(result),self.clock()))
                connection.execute('INSERT INTO asset_events VALUES(?,?,?,?,?,?)',('asset_event_'+request.review_id,request.asset_id,version,
                    request.action+'_'+request.decision,canonical(result),self.clock()))
        if request.action=='QUALITY' and request.decision=='APPROVE' and result['presentation']!='APPLIED':
            with self.repository.connection() as connection:
                asset=connection.execute('SELECT * FROM media_assets WHERE asset_id=?',(request.asset_id,)).fetchone()
            if asset and asset['job_id']:
                try:
                    self.assets.apply_accepted(asset['job_id'],request.asset_id,result['asset_version'])
                    result={**result,'presentation':'APPLIED'}
                except RepositoryError as error:
                    result={**result,'presentation':'DEFERRED','presentation_error':error.code}
                with self.repository.transaction() as connection:
                    connection.execute('UPDATE asset_reviews SET result_json=? WHERE review_id=?',(canonical(result),request.review_id))
        return result
