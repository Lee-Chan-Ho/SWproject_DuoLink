"""One durable synthesis at a time. Completion rechecks deletion and every lease fence."""
import hashlib
import subprocess
import time
from uuid import uuid4
from app.image_manager.repository import RepositoryError,canonical
from app.image_manager.file_guard import asset_guard
from app.media_api.access import VerifiedSession
from app.voice.audio import normalize_reference


class SynthesisWorker:
    def __init__(self,store,engine,*,clock=time.time,timeout=180):
        self.store,self.engine,self.clock,self.timeout=store,engine,clock,timeout

    def _actor(self,con,row):
        scope=self.store.repository.scope(con,row['owner_scope'],epoch=row['owner_epoch'])
        actor=VerifiedSession(scope['principal_id'],row['auth_epoch'],row['owner_scope'],row['owner_epoch'],self.clock()+self.timeout)
        self.store._scope(con,actor)
        self.store._profile(con,actor,row['profile_id'],row['profile_version'])
        return actor

    def _valid(self,con,row,token):
        if not row or row['status']!='RUNNING' or row['lease_token']!=token or row['deadline']<=self.clock():
            raise RepositoryError('VOICE_LEASE_REVOKED')
        return self._actor(con,row)

    def run_once(self):
        (self.store.directory/'engine').mkdir(exist_ok=True)
        with asset_guard(self.store.directory/'engine'):
            return self._run_once()

    def _run_once(self):
        with self.store.repository.transaction() as con:
            con.execute("UPDATE voice_jobs SET status='TIMED_OUT',lease_token=NULL,error='VOICE_DEADLINE' WHERE status='RUNNING' AND deadline<=?",(self.clock(),))
            if con.execute("SELECT 1 FROM voice_jobs WHERE status='RUNNING'").fetchone():return None
            rows=con.execute("SELECT * FROM voice_jobs WHERE status='QUEUED' ORDER BY created_at LIMIT 32").fetchall()
            row=None
            for candidate in rows:
                try:self._actor(con,candidate)
                except RepositoryError:
                    con.execute("UPDATE voice_jobs SET status='CANCELLED',text='',error='VOICE_OWNER_OR_PROFILE_REVOKED' WHERE job_id=?",(candidate['job_id'],));continue
                row=dict(candidate);break
            if row is None:return None
            token=uuid4().hex
            deadline=self.clock()+self.timeout
            con.execute("UPDATE voice_jobs SET status='RUNNING',lease_token=?,deadline=? WHERE job_id=?",(token,deadline,row['job_id']))
            profile=dict(con.execute('SELECT * FROM voice_profiles WHERE profile_id=?',(row['profile_id'],)).fetchone())
        try:
            reference=self.store.path(profile['file_path'])
            if hashlib.sha256(reference.read_bytes()).hexdigest()!=profile['sha256']:raise RuntimeError('VOICE_REFERENCE_CHANGED')
            output=self.engine.synthesize(reference,profile['reference_text'],row['text'],timeout=self.timeout)
            audio=normalize_reference(output.wav,minimum=0.05,maximum=120,quality=False)
            relative='results/'+row['job_id']+'.wav'
            with asset_guard(self.store.directory):
                with self.store.repository.connection() as con:
                    current=con.execute('SELECT * FROM voice_jobs WHERE job_id=?',(row['job_id'],)).fetchone()
                    self._valid(con,current,token)
                path=self.store.path(relative);path.parent.mkdir(parents=True,exist_ok=True)
                with path.open('xb') as stream:stream.write(audio.wav)
                try:
                    with self.store.repository.transaction() as con:
                        current=con.execute('SELECT * FROM voice_jobs WHERE job_id=?',(row['job_id'],)).fetchone()
                        self._valid(con,current,token)
                        con.execute("UPDATE voice_jobs SET status='SUCCEEDED',result_path=?,result_sha256=?,engine_json=?,lease_token=NULL WHERE job_id=?",
                            (relative,hashlib.sha256(audio.wav).hexdigest(),canonical(output.engine),row['job_id']))
                except BaseException:path.unlink(missing_ok=True);raise
        except Exception as error:
            timed_out=isinstance(error,subprocess.TimeoutExpired) or self.clock()>=deadline
            # Never persist exception messages: they may contain private paths/text.
            with self.store.repository.transaction() as con:
                con.execute("UPDATE voice_jobs SET status=?,lease_token=NULL,error=? WHERE job_id=? AND status='RUNNING' AND lease_token=?",
                    ('TIMED_OUT' if timed_out else 'FAILED','VOICE_DEADLINE' if timed_out else 'VOICE_SYNTHESIS_FAILED',row['job_id'],token))
        return row['job_id']
