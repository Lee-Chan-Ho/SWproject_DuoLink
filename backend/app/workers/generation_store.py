from __future__ import annotations

import json
import time
from uuid import uuid4
from app.image_manager.repository import MediaRepository, RepositoryError, canonical
from app.media_api.schemas import SceneComposition

OPEN = ('QUEUED','CLAIMED','SUBMITTING','RUNNING','SUBMISSION_UNKNOWN','RECONCILING','TIMED_OUT','POSTPROCESSING')


class GenerationQueue:
    def __init__(self, repository: MediaRepository, *, clock=time.time, lease_seconds=60, deadline_seconds=300,
                 global_limit=10, owner_limit=2):
        self.repository, self.clock = repository, clock
        self.lease_seconds, self.deadline_seconds = lease_seconds, deadline_seconds
        self.global_limit, self.owner_limit = global_limit, owner_limit

    def synchronize(self, connection=None, context_id=None):
        if connection is None and context_id is None:
            with self.repository.connection() as read:
                contexts=[row[0] for row in read.execute('''SELECT DISTINCT i.context_id FROM generation_intents i
                    JOIN contexts c ON c.context_id=i.context_id JOIN candidate_plans p ON p.candidate_id=c.candidate_id
                    LEFT JOIN generation_jobs j ON j.job_id=i.job_id WHERE j.job_id IS NULL AND i.status='QUEUED' ''')]
            created=[]
            for context in contexts:
                try: created.extend(self.synchronize(context_id=context))
                except RepositoryError as error:
                    if error.code!='GENERATION_QUEUE_FULL': raise
            return created
        if connection is None:
            with self.repository.transaction() as connection:
                return self.synchronize(connection,context_id)
        # A prepared plan alone cannot enqueue work: its committed context and intent must exist.
        rows = connection.execute('''SELECT i.*,p.plans_json FROM generation_intents i
            JOIN contexts c ON c.context_id=i.context_id JOIN candidate_plans p ON p.candidate_id=c.candidate_id
            LEFT JOIN generation_jobs j ON j.job_id=i.job_id WHERE j.job_id IS NULL''').fetchall()
        created=[]
        for row in rows:
            if context_id is not None and row['context_id']!=context_id: continue
            try: self.repository.scope(connection,row['owner_scope'],epoch=row['owner_epoch'])
            except RepositoryError: continue
            if row['status'] != 'QUEUED': continue
            plan = json.loads(row['plans_json']).get(row['element_id'])
            if not plan or plan['intent_hash'] != row['intent_hash']: raise RepositoryError('PLAN_COMMIT_MISMATCH')
            marks=','.join('?' for _ in OPEN)
            count=connection.execute(f"SELECT count(*) FROM generation_jobs WHERE status IN ({marks}) AND NOT(status='TIMED_OUT' AND lease_token IS NULL)",OPEN).fetchone()[0]
            owned=connection.execute(f'''SELECT count(*) FROM generation_jobs j JOIN generation_intents i ON i.job_id=j.job_id
                WHERE i.owner_scope=? AND j.status IN ({marks}) AND NOT(j.status='TIMED_OUT' AND j.lease_token IS NULL)''',(row['owner_scope'],*OPEN)).fetchone()[0]
            if count >= self.global_limit or owned >= self.owner_limit:
                if not created: raise RepositoryError('GENERATION_QUEUE_FULL',429)
                break
            connection.execute('INSERT INTO generation_jobs(job_id,plan_json,created_at,expected_cancel_version) VALUES(?,?,?,?)',
                (row['job_id'],canonical(plan),self.clock(),row['cancel_version']))
            created.append(row['job_id'])
            self._project_pending(connection,row['context_id'],row['job_id'],add=True)
        return created

    def _project_pending(self, connection, context_id, job_id, *, add):
        try: head=self.repository._head(connection,context_id)
        except RepositoryError: return
        pending=list(head.pending_job_ids)
        if add and job_id not in pending: pending.append(job_id)
        if not add: pending=[value for value in pending if value!=job_id]
        if pending==head.pending_job_ids: return
        value=head.model_dump(); value.update(pending_job_ids=pending,composition_id='cmp_'+uuid4().hex,composition_revision=head.composition_revision+1)
        updated=SceneComposition.model_validate(value)
        connection.execute('INSERT INTO compositions VALUES(?,?,?,?)',(context_id,updated.composition_revision,updated.composition_id,updated.model_dump_json()))
        connection.execute('UPDATE heads SET revision=? WHERE context_id=?',(updated.composition_revision,context_id))

    @staticmethod
    def joined(connection, job_id):
        row=connection.execute('''SELECT j.*, i.context_id,i.owner_scope,i.owner_epoch,i.element_id,i.intent_hash,
            i.cancel_version,i.status AS intent_status FROM generation_jobs j JOIN generation_intents i ON i.job_id=j.job_id
            WHERE j.job_id=?''',(job_id,)).fetchone()
        if row is None: raise RepositoryError('JOB_NOT_FOUND',404)
        return dict(row)

    def get(self, job_id, owner_scope=None, owner_epoch=None):
        with self.repository.transaction() as connection:
            row=self.joined(connection,job_id)
            if owner_scope is not None and row['owner_scope'] != owner_scope: raise RepositoryError('JOB_NOT_FOUND',404)
            self.repository.scope(connection,row['owner_scope'],epoch=owner_epoch if owner_epoch is not None else row['owner_epoch'])
            return row

    def _valid(self, connection, row, token, *, allow_cancelled=False):
        if row['lease_token'] != token or (row['lease_until'] or 0) <= self.clock(): raise RepositoryError('LEASE_LOST')
        if not allow_cancelled:
            self.repository.scope(connection,row['owner_scope'],epoch=row['owner_epoch'])
            if row['cancel_version'] != row['expected_cancel_version'] or row['intent_status']=='CANCELLED': raise RepositoryError('JOB_CANCELLED')

    def claim(self, worker_id):
        with self.repository.transaction() as connection:
            held=connection.execute('SELECT job_id FROM gpu_slot WHERE slot=1').fetchone()[0]
            if held:
                row=self.joined(connection,held)
                if (row['lease_until'] or 0) > self.clock(): return None
                if not row['attempt_id']:
                    self._release(connection,held)
                    connection.execute("UPDATE generation_jobs SET status='QUEUED' WHERE job_id=?",(held,))
                else:
                    token=uuid4().hex
                    connection.execute("UPDATE generation_jobs SET lease_token=?,lease_owner=?,lease_until=?,status='RECONCILING' WHERE job_id=?",
                        (token,worker_id,self.clock()+self.lease_seconds,held))
                    return self.joined(connection,held)
            rows=connection.execute("SELECT job_id FROM generation_jobs WHERE status='QUEUED' ORDER BY priority DESC,created_at,rowid").fetchall()
            for item in rows:
                row=self.joined(connection,item['job_id'])
                try:
                    self.repository.scope(connection,row['owner_scope'],epoch=row['owner_epoch'])
                    if row['intent_status']=='CANCELLED': raise RepositoryError('JOB_CANCELLED')
                except RepositoryError:
                    connection.execute("UPDATE generation_jobs SET status='CANCELLED' WHERE job_id=?",(row['job_id'],)); continue
                token=uuid4().hex
                connection.execute("UPDATE generation_jobs SET status='CLAIMED',lease_token=?,lease_owner=?,lease_until=? WHERE job_id=?",
                    (token,worker_id,self.clock()+self.lease_seconds,row['job_id']))
                connection.execute('UPDATE gpu_slot SET job_id=? WHERE slot=1',(row['job_id'],))
                return self.joined(connection,row['job_id'])
        return None

    def heartbeat(self, job_id, token):
        with self.repository.transaction() as connection:
            row=self.joined(connection,job_id); self._valid(connection,row,token,allow_cancelled=True)
            connection.execute('UPDATE generation_jobs SET lease_until=? WHERE job_id=?',(self.clock()+self.lease_seconds,job_id))
            return self.joined(connection,job_id)

    @staticmethod
    def _release(connection, job_id):
        connection.execute('UPDATE gpu_slot SET job_id=NULL WHERE slot=1 AND job_id=?',(job_id,))
        connection.execute('UPDATE generation_jobs SET lease_token=NULL,lease_owner=NULL,lease_until=NULL WHERE job_id=?',(job_id,))

    def defer(self, job_id, token, error):
        with self.repository.transaction() as connection:
            row=self.joined(connection,job_id); self._valid(connection,row,token,allow_cancelled=True)
            if row['attempt_id']: raise RepositoryError('ATTEMPT_ALREADY_RECORDED')
            connection.execute("UPDATE generation_jobs SET status='QUEUED',last_error=? WHERE job_id=?",(error,job_id)); self._release(connection,job_id)

    def begin_attempt(self, job_id, token, payload, graph_hash):
        with self.repository.transaction() as connection:
            row=self.joined(connection,job_id); self._valid(connection,row,token)
            if row['attempt_id']: raise RepositoryError('ATTEMPT_ALREADY_RECORDED')
            attempt_id=uuid4().hex; prompt_id=str(uuid4())
            payload={**payload,'prompt_id':prompt_id,'client_id':job_id,
                'extra_data':{'duolink_attempt_id':attempt_id,'duolink_job_id':job_id,'duolink_graph_sha256':graph_hash}}
            connection.execute('INSERT INTO generation_attempts(attempt_id,job_id,prompt_id,graph_hash,payload_json,status,created_at) VALUES(?,?,?,?,?,?,?)',
                (attempt_id,job_id,prompt_id,graph_hash,canonical(payload),'PREPARING',self.clock()))
            connection.execute("UPDATE generation_jobs SET attempt_id=?,deadline=? WHERE job_id=?",
                (attempt_id,self.clock()+self.deadline_seconds,job_id))
            return dict(connection.execute('SELECT * FROM generation_attempts WHERE attempt_id=?',(attempt_id,)).fetchone())

    def arm_submission(self, job_id, token):
        with self.repository.transaction() as connection:
            row=self.joined(connection,job_id); self._valid(connection,row,token)
            attempt=connection.execute('SELECT * FROM generation_attempts WHERE attempt_id=?',(row['attempt_id'],)).fetchone()
            if attempt is None or attempt['status']!='PREPARING': raise RepositoryError('SUBMISSION_ALREADY_ARMED')
            connection.execute("UPDATE generation_attempts SET status='SUBMITTING' WHERE attempt_id=?",(row['attempt_id'],))
            connection.execute("UPDATE generation_jobs SET status='SUBMITTING' WHERE job_id=?",(job_id,))

    def hold_preparing(self, job_id, token, error):
        with self.repository.transaction() as connection:
            row=self.joined(connection,job_id); self._valid(connection,row,token)
            attempt=connection.execute('SELECT status FROM generation_attempts WHERE attempt_id=?',(row['attempt_id'],)).fetchone()
            if not attempt or attempt['status']!='PREPARING': raise RepositoryError('SUBMISSION_ALREADY_ARMED')
            connection.execute("UPDATE generation_jobs SET status='CLAIMED',last_error=? WHERE job_id=?",(error,job_id))

    def attempt(self, job_id):
        with self.repository.connection() as connection:
            row=connection.execute('''SELECT a.* FROM generation_attempts a JOIN generation_jobs j ON j.attempt_id=a.attempt_id WHERE j.job_id=?''',(job_id,)).fetchone()
            return dict(row) if row else None

    def mark(self, job_id, token, status, error=None, *, terminal=False, history=None):
        with self.repository.transaction() as connection:
            row=self.joined(connection,job_id); self._valid(connection,row,token,allow_cancelled=True)
            # Never erase a logical cancellation merely because remote computation kept running.
            if row['intent_status']=='CANCELLED' and terminal: status='CANCELLED'
            connection.execute('UPDATE generation_jobs SET status=?,last_error=? WHERE job_id=?',(status,error,job_id))
            if row['attempt_id']:
                connection.execute('UPDATE generation_attempts SET status=?,last_error=?,history_json=COALESCE(?,history_json) WHERE attempt_id=?',
                    (status,error,canonical(history) if history is not None else None,row['attempt_id']))
            if terminal:
                connection.execute("UPDATE generation_intents SET status=? WHERE job_id=? AND status!='CANCELLED'",(status,job_id))
                self._release(connection,job_id)
                self._project_pending(connection,row['context_id'],job_id,add=False)

    def cancel(self, job_id, owner_scope, owner_epoch):
        with self.repository.transaction() as connection:
            row=self.joined(connection,job_id)
            if row['owner_scope']!=owner_scope: raise RepositoryError('JOB_NOT_FOUND',404)
            self.repository.scope(connection,owner_scope,epoch=owner_epoch)
            if row['status'] in ('READY','FAILED','REJECTED'): return row
            connection.execute("UPDATE generation_intents SET status='CANCELLED',cancel_version=cancel_version+1 WHERE job_id=? AND status!='CANCELLED'",(job_id,))
            connection.execute("UPDATE generation_jobs SET status='CANCELLED' WHERE job_id=?",(job_id,))
            connection.execute("UPDATE media_assets SET lifecycle='BLOCKED',reuse_scope='NONE',version=version+1 WHERE job_id=? AND quality_status='REVIEW_PENDING' AND lifecycle='ACTIVE'",(job_id,))
            # Keep the GPU slot until a potentially submitted remote job has a known terminal result.
            attempt=connection.execute('SELECT status FROM generation_attempts WHERE attempt_id=?',(row['attempt_id'],)).fetchone() if row['attempt_id'] else None
            if not attempt or attempt['status']=='PREPARING': self._release(connection,job_id)
            self._project_pending(connection,row['context_id'],job_id,add=False)
            return self.joined(connection,job_id)
