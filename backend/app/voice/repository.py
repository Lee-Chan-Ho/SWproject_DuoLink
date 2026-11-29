"""Private voice profiles and bounded durable synthesis jobs. No GPU/network calls."""
import base64
import binascii
import hashlib
import json
from pathlib import Path
import time
from contextlib import contextmanager
from uuid import uuid4
from app.image_manager.repository import RepositoryError,canonical,digest
from app.image_manager.file_guard import asset_guard
from app.voice.audio import normalize_reference
from app.voice.models import CONSENT_VERSION

SCHEMA='''
CREATE TABLE IF NOT EXISTS voice_revisions (
 owner_scope TEXT PRIMARY KEY REFERENCES scopes(scope_id), revision INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS voice_profiles (
 profile_id TEXT PRIMARY KEY, owner_scope TEXT NOT NULL REFERENCES scopes(scope_id),
 owner_epoch INTEGER NOT NULL, auth_epoch INTEGER NOT NULL, version INTEGER NOT NULL,
 request_id TEXT NOT NULL, request_hash TEXT NOT NULL, status TEXT NOT NULL,
 consent_version TEXT NOT NULL, consent_at REAL NOT NULL, reference_text TEXT NOT NULL,
 file_path TEXT, sha256 TEXT NOT NULL, seconds REAL NOT NULL, sample_id TEXT NOT NULL,
 UNIQUE(owner_scope,owner_epoch,request_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS voice_active_profile ON voice_profiles(owner_scope)
 WHERE status='REGISTERED';
CREATE TABLE IF NOT EXISTS voice_jobs (
 job_id TEXT PRIMARY KEY, owner_scope TEXT NOT NULL REFERENCES scopes(scope_id),
 owner_epoch INTEGER NOT NULL, auth_epoch INTEGER NOT NULL, request_id TEXT NOT NULL,
 request_hash TEXT NOT NULL, profile_id TEXT NOT NULL REFERENCES voice_profiles(profile_id),
 profile_version INTEGER NOT NULL, session_id TEXT NOT NULL, context_id TEXT NOT NULL,
 message_id TEXT NOT NULL, text TEXT NOT NULL, status TEXT NOT NULL,
 created_at REAL NOT NULL, deadline REAL, lease_token TEXT, result_path TEXT,
 result_sha256 TEXT, error TEXT, engine_json TEXT,
 UNIQUE(owner_scope,owner_epoch,request_id)
);
CREATE INDEX IF NOT EXISTS voice_waiting ON voice_jobs(status,created_at);
CREATE TABLE IF NOT EXISTS voice_cancelled_requests (
 owner_scope TEXT NOT NULL, owner_epoch INTEGER NOT NULL, request_id TEXT NOT NULL,
 PRIMARY KEY(owner_scope,owner_epoch,request_id)
);
CREATE TABLE IF NOT EXISTS voice_request_aliases (
 owner_scope TEXT NOT NULL, owner_epoch INTEGER NOT NULL, request_id TEXT NOT NULL,
 request_hash TEXT NOT NULL, job_id TEXT NOT NULL REFERENCES voice_jobs(job_id),
 PRIMARY KEY(owner_scope,owner_epoch,request_id)
);
'''
TERMINAL={'SUCCEEDED','FAILED','CANCELLED','TIMED_OUT'}


class VoiceRepository:
    def __init__(self,repository,directory:Path,*,clock=time.time):
        self.repository,self.directory,self.clock=repository,Path(directory).resolve(),clock
        self.directory.mkdir(parents=True,exist_ok=True)
        with repository.connection() as con:con.executescript(SCHEMA)

    def _scope(self,con,actor):
        scope=self.repository.scope(con,actor.owner_scope,epoch=actor.owner_epoch)
        if scope['kind']!='USER' or scope['principal_id']!=actor.principal_id or scope['auth_epoch']!=actor.auth_epoch:
            raise RepositoryError('VOICE_OWNER_REVOKED',403)
        if con.execute("SELECT 1 FROM sqlite_master WHERE name='storage_deletions'").fetchone() and con.execute('SELECT 1 FROM storage_deletions WHERE scope_id=?',(actor.owner_scope,)).fetchone():
            raise RepositoryError('VOICE_OWNER_REVOKED',403)

    def path(self,name):
        path=(self.directory/name).resolve()
        if not path.is_relative_to(self.directory):raise RepositoryError('VOICE_PATH_INVALID')
        return path

    @contextmanager
    def _new_reference(self,relative):
        try:yield
        except BaseException:
            self.path(relative).unlink(missing_ok=True)
            raise

    @staticmethod
    def profile_dto(row):
        return {key:row[key] for key in ('profile_id','version','status','consent_version','consent_at','seconds','sample_id')}

    @staticmethod
    def job_dto(row):
        return {key:row[key] for key in ('job_id','status','profile_id','profile_version','session_id','context_id','message_id','error')}

    def current(self,actor):
        return self.status(actor)['profile']

    def status(self,actor):
        with self.repository.connection() as con:
            self._scope(con,actor)
            row=con.execute("SELECT * FROM voice_profiles WHERE owner_scope=? AND owner_epoch=? AND auth_epoch=? AND status='REGISTERED'",(actor.owner_scope,actor.owner_epoch,actor.auth_epoch)).fetchone()
            revision=con.execute('SELECT revision FROM voice_revisions WHERE owner_scope=?',(actor.owner_scope,)).fetchone()
            return {'profile':self.profile_dto(row) if row else None,'revision':revision[0] if revision else 0}

    def register(self,actor,body):
        try:data=base64.b64decode(body.audio_base64,validate=True)
        except (ValueError,binascii.Error):raise RepositoryError('VOICE_ENCODING_INVALID',422) from None
        audio=normalize_reference(data)
        fingerprint=digest({'request':body.model_dump(exclude={'audio_base64'}),'sha256':hashlib.sha256(data).hexdigest()})
        profile_id='voice_'+uuid4().hex;relative='references/'+profile_id+'.wav'
        with asset_guard(self.directory):
            with self._new_reference(relative),self.repository.transaction() as con:
                self._scope(con,actor)
                prior=con.execute('SELECT * FROM voice_profiles WHERE owner_scope=? AND owner_epoch=? AND request_id=?',(actor.owner_scope,actor.owner_epoch,body.request_id)).fetchone()
                if prior:
                    if prior['request_hash']!=fingerprint:raise RepositoryError('VOICE_REQUEST_CONFLICT')
                    if prior['status']!='REGISTERED' or prior['auth_epoch']!=actor.auth_epoch:raise RepositoryError('VOICE_PROFILE_REVOKED')
                    return self.profile_dto(prior)
                old=con.execute("SELECT * FROM voice_profiles WHERE owner_scope=? AND status='REGISTERED'",(actor.owner_scope,)).fetchall()
                revision=con.execute('SELECT revision FROM voice_revisions WHERE owner_scope=?',(actor.owner_scope,)).fetchone()
                version=(revision[0] if revision else 0)+1
                if body.expected_revision!=version-1:raise RepositoryError('VOICE_REVISION_CONFLICT')
                # Serialize writes/deletion with the same private directory guard.
                path=self.path(relative);path.parent.mkdir(parents=True,exist_ok=True)
                try:
                    with path.open('xb') as stream:stream.write(audio.wav)
                    con.execute("UPDATE voice_profiles SET status='DELETED',file_path=NULL,reference_text='' WHERE owner_scope=? AND status='REGISTERED'",(actor.owner_scope,))
                    con.execute("UPDATE voice_jobs SET status='CANCELLED',text='',lease_token=NULL WHERE owner_scope=?",(actor.owner_scope,))
                    con.execute('INSERT INTO voice_profiles VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                        (profile_id,actor.owner_scope,actor.owner_epoch,actor.auth_epoch,version,body.request_id,fingerprint,'REGISTERED',CONSENT_VERSION,self.clock(),body.reference_text,relative,hashlib.sha256(audio.wav).hexdigest(),audio.seconds,body.sample_id))
                    con.execute('INSERT INTO voice_revisions VALUES(?,?) ON CONFLICT(owner_scope) DO UPDATE SET revision=excluded.revision',(actor.owner_scope,version))
                except BaseException:
                    path.unlink(missing_ok=True);raise
            for row in old:
                if row['file_path']:self.path(row['file_path']).unlink(missing_ok=True)
            self._remove_cancelled_results(actor.owner_scope)
        return self.current(actor)

    def _profile(self,con,actor,profile_id,version):
        self._scope(con,actor)
        row=con.execute('SELECT * FROM voice_profiles WHERE profile_id=? AND owner_scope=? AND owner_epoch=? AND auth_epoch=?',
            (profile_id,actor.owner_scope,actor.owner_epoch,actor.auth_epoch)).fetchone()
        if not row:raise RepositoryError('VOICE_PROFILE_NOT_FOUND',404)
        if row['status']!='REGISTERED':raise RepositoryError('VOICE_PROFILE_REVOKED')
        if row['version']!=version:raise RepositoryError('VOICE_PROFILE_VERSION_CONFLICT')
        return row

    def _remove_cancelled_results(self,scope):
        with self.repository.connection() as con:
            rows=con.execute("SELECT job_id,result_path FROM voice_jobs WHERE owner_scope=? AND status='CANCELLED'",(scope,)).fetchall()
        for row in rows:self.path(row['result_path'] or 'results/'+row['job_id']+'.wav').unlink(missing_ok=True)
        with self.repository.transaction() as con:
            con.execute("UPDATE voice_jobs SET result_path=NULL,result_sha256=NULL WHERE owner_scope=? AND status='CANCELLED'",(scope,))

    def delete(self,actor,profile_id,version):
        with asset_guard(self.directory):
            with self.repository.transaction() as con:
                self._scope(con,actor)
                row=con.execute('SELECT * FROM voice_profiles WHERE profile_id=? AND owner_scope=? AND owner_epoch=? AND auth_epoch=?',
                    (profile_id,actor.owner_scope,actor.owner_epoch,actor.auth_epoch)).fetchone()
                if not row:raise RepositoryError('VOICE_PROFILE_NOT_FOUND',404)
                if row['version']!=version:raise RepositoryError('VOICE_PROFILE_VERSION_CONFLICT')
                if row['status']!='DELETED':con.execute('UPDATE voice_revisions SET revision=revision+1 WHERE owner_scope=?',(actor.owner_scope,))
                con.execute("UPDATE voice_profiles SET status='DELETED',file_path=NULL,reference_text='' WHERE profile_id=?",(profile_id,))
                con.execute("UPDATE voice_jobs SET status='CANCELLED',text='',lease_token=NULL WHERE profile_id=?",(profile_id,))
            self.path(row['file_path'] or 'references/'+profile_id+'.wav').unlink(missing_ok=True)
            self._remove_cancelled_results(actor.owner_scope)
        return {'profile_id':profile_id,'status':'DELETED'}

    def enqueue(self,actor,body):
        if not body.text.strip():raise RepositoryError('VOICE_TEXT_REQUIRED',422)
        fingerprint=digest(body.model_dump())
        with self.repository.transaction() as con:
            self._profile(con,actor,body.profile_id,body.profile_version)
            if con.execute('SELECT 1 FROM voice_cancelled_requests WHERE owner_scope=? AND owner_epoch=? AND request_id=?',(actor.owner_scope,actor.owner_epoch,body.request_id)).fetchone():
                raise RepositoryError('VOICE_REQUEST_CANCELLED')
            alias=con.execute('SELECT * FROM voice_request_aliases WHERE owner_scope=? AND owner_epoch=? AND request_id=?',(actor.owner_scope,actor.owner_epoch,body.request_id)).fetchone()
            if alias:
                if alias['request_hash']!=fingerprint:raise RepositoryError('VOICE_REQUEST_CONFLICT')
                return self.job_dto(self._job(con,actor,alias['job_id']))
            prior=con.execute('SELECT * FROM voice_jobs WHERE owner_scope=? AND owner_epoch=? AND request_id=?',(actor.owner_scope,actor.owner_epoch,body.request_id)).fetchone()
            if prior:
                if prior['request_hash']!=fingerprint:raise RepositoryError('VOICE_REQUEST_CONFLICT')
                if prior['auth_epoch']!=actor.auth_epoch:raise RepositoryError('VOICE_OWNER_REVOKED',403)
                return self.job_dto(prior)
            # Automatic retries are deliberately zero; explicit new request IDs
            # can retry a failed line at most twice (3 total attempts).
            attempts=con.execute('SELECT count(*) FROM voice_jobs WHERE owner_scope=? AND profile_id=? AND session_id=? AND context_id=? AND message_id=?',
                (actor.owner_scope,body.profile_id,body.session_id,body.context_id,body.message_id)).fetchone()[0]
            if attempts>=3:raise RepositoryError('VOICE_RETRY_LIMIT',429)
            duplicate=con.execute("SELECT * FROM voice_jobs WHERE owner_scope=? AND profile_id=? AND session_id=? AND context_id=? AND message_id=? AND status IN ('QUEUED','RUNNING','SUCCEEDED')",
                (actor.owner_scope,body.profile_id,body.session_id,body.context_id,body.message_id)).fetchone()
            if duplicate:
                if duplicate['text']!=body.text:raise RepositoryError('VOICE_MESSAGE_CONFLICT')
                con.execute('INSERT INTO voice_request_aliases VALUES(?,?,?,?,?)',(actor.owner_scope,actor.owner_epoch,body.request_id,fingerprint,duplicate['job_id']))
                return self.job_dto(duplicate)
            if con.execute("SELECT count(*) FROM voice_jobs WHERE status IN ('QUEUED','RUNNING')").fetchone()[0]>=32:
                raise RepositoryError('VOICE_QUEUE_FULL',429)
            job_id='synth_'+uuid4().hex
            con.execute('''INSERT INTO voice_jobs(job_id,owner_scope,owner_epoch,auth_epoch,request_id,request_hash,profile_id,profile_version,
                session_id,context_id,message_id,text,status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                (job_id,actor.owner_scope,actor.owner_epoch,actor.auth_epoch,body.request_id,fingerprint,body.profile_id,body.profile_version,
                 body.session_id,body.context_id,body.message_id,body.text,'QUEUED',self.clock()))
            return self.job_dto(con.execute('SELECT * FROM voice_jobs WHERE job_id=?',(job_id,)).fetchone())

    def _job(self,con,actor,job_id):
        self._scope(con,actor)
        row=con.execute('SELECT * FROM voice_jobs WHERE job_id=? AND owner_scope=? AND owner_epoch=? AND auth_epoch=?',
            (job_id,actor.owner_scope,actor.owner_epoch,actor.auth_epoch)).fetchone()
        if not row:raise RepositoryError('VOICE_JOB_NOT_FOUND',404)
        self._profile(con,actor,row['profile_id'],row['profile_version'])
        return row

    def job(self,actor,job_id):
        with self.repository.connection() as con:return self.job_dto(self._job(con,actor,job_id))

    def cancel(self,actor,job_id):
        with asset_guard(self.directory):
            with self.repository.transaction() as con:
                row=self._job(con,actor,job_id)
                con.execute("UPDATE voice_jobs SET status='CANCELLED',lease_token=NULL,text='' WHERE job_id=?",(job_id,))
            self._remove_cancelled_results(actor.owner_scope)
        return {**self.job_dto(row),'status':'CANCELLED'}

    def result(self,actor,job_id):
        with self.repository.connection() as con:
            row=self._job(con,actor,job_id)
            if row['status']!='SUCCEEDED' or not row['result_path']:raise RepositoryError('VOICE_RESULT_UNAVAILABLE',404)
            try:data=self.path(row['result_path']).read_bytes()
            except OSError:raise RepositoryError('VOICE_RESULT_UNAVAILABLE',404) from None
            if hashlib.sha256(data).hexdigest()!=row['result_sha256']:raise RepositoryError('VOICE_RESULT_UNAVAILABLE',404)
            return data

    def cancel_request(self,actor,request_id):
        with asset_guard(self.directory):
            with self.repository.transaction() as con:
                self._scope(con,actor)
                con.execute('INSERT OR IGNORE INTO voice_cancelled_requests VALUES(?,?,?)',(actor.owner_scope,actor.owner_epoch,request_id))
                con.execute("""UPDATE voice_jobs SET status='CANCELLED',text='',lease_token=NULL WHERE owner_scope=? AND owner_epoch=?
                    AND (request_id=? OR job_id IN (SELECT job_id FROM voice_request_aliases WHERE owner_scope=? AND owner_epoch=? AND request_id=?))""",
                    (actor.owner_scope,actor.owner_epoch,request_id,actor.owner_scope,actor.owner_epoch,request_id))
            self._remove_cancelled_results(actor.owner_scope)
        return {'request_id':request_id,'status':'CANCELLED'}
