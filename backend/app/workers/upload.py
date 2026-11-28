"""Attempt-specific remote writes. A lost lease never means that remote I/O has stopped."""
from __future__ import annotations
import hashlib
import json
import random
import argparse
from pathlib import Path
import time
from uuid import uuid4

from app.image_manager.repository import RepositoryError,canonical
from app.image_manager.storage import StorageError
from app.image_manager.storage_schema import SCHEMA


class UploadStore:
    def __init__(self,repository,assets,*,prefix='duolink-private',clock=time.time,jitter=None):
        if not prefix or not prefix.replace('-','').replace('_','').isalnum(): raise ValueError('Invalid storage prefix')
        self.repository,self.assets,self.prefix,self.clock=repository,assets,prefix,clock
        self.jitter=jitter or (lambda:random.uniform(0,1))
        with repository.connection() as con:
            con.executescript(SCHEMA); current=con.execute('PRAGMA user_version').fetchone()[0]
            con.execute(f'PRAGMA user_version={max(4,current)}')

    def synchronize(self):
        with self.repository.transaction() as con:
            for scope in con.execute("SELECT * FROM scopes WHERE status!='ACTIVE' AND deletion_id IS NOT NULL").fetchall():
                key=f"{self.prefix}/tombstones/{scope['scope_id']}/{scope['lifecycle_epoch']}/{scope['deletion_id']}.json"
                con.execute("INSERT OR IGNORE INTO storage_deletions VALUES(?,?,?,'PENDING_RECONCILIATION',?,?,NULL)",
                    (scope['scope_id'],scope['deletion_id'],scope['lifecycle_epoch'],key,self.clock()))
                con.execute("UPDATE upload_jobs SET status='CANCELLED',lease_token=NULL,lease_until=NULL WHERE asset_id IN (SELECT asset_id FROM media_assets WHERE owner_scope=?)",(scope['scope_id'],))
                con.execute('DELETE FROM remote_heads WHERE asset_id IN (SELECT asset_id FROM media_assets WHERE owner_scope=?)',(scope['scope_id'],))
            rows=con.execute('''SELECT a.* FROM media_assets a JOIN scopes s ON s.scope_id=a.owner_scope
                WHERE a.lifecycle='ACTIVE' AND a.quality_status='ACCEPTED' AND s.status='ACTIVE' AND s.lifecycle_epoch=a.owner_epoch''').fetchall()
            for asset in rows:
                old=con.execute('SELECT * FROM upload_jobs WHERE asset_id=?',(asset['asset_id'],)).fetchone()
                if old is None:
                    con.execute("INSERT INTO upload_jobs(asset_id,expected_version,owner_epoch,status) VALUES(?,?,?,'QUEUED')",(asset['asset_id'],asset['version'],asset['owner_epoch']))
                elif old['expected_version']!=asset['version']:
                    con.execute("UPDATE upload_jobs SET expected_version=?,owner_epoch=?,status='QUEUED',attempts=0,next_attempt=0,lease_token=NULL,lease_until=NULL,current_attempt=NULL WHERE asset_id=?",
                        (asset['version'],asset['owner_epoch'],asset['asset_id']))

    def _asset(self,con,asset_id):
        row=con.execute('SELECT * FROM media_assets WHERE asset_id=?',(asset_id,)).fetchone()
        if row is None: raise RepositoryError('ASSET_NOT_FOUND',404)
        self.assets._authorized(con,row,row['owner_scope'],row['owner_epoch'])
        return dict(row)

    def claim(self):
        with self.repository.transaction() as con:
            rows=con.execute("SELECT * FROM upload_jobs WHERE status IN ('QUEUED','RETRY','UPLOADING') AND next_attempt<=? AND (lease_until IS NULL OR lease_until<=?) ORDER BY rowid",(self.clock(),self.clock())).fetchall()
            for row in rows:
                try: asset=self._asset(con,row['asset_id'])
                except RepositoryError:
                    con.execute("UPDATE upload_jobs SET status='CANCELLED',lease_token=NULL,lease_until=NULL WHERE asset_id=?",(row['asset_id'],)); continue
                if asset['version']!=row['expected_version']: continue
                if row['attempts']>=5:
                    con.execute("UPDATE upload_jobs SET status='FAILED' WHERE asset_id=?",(row['asset_id'],)); continue
                token=uuid4().hex
                con.execute("UPDATE upload_jobs SET status='UPLOADING',lease_token=?,lease_until=? WHERE asset_id=?",(token,self.clock()+60,row['asset_id']))
                return asset,token
        return None

    def _valid(self,con,asset_id,token,version):
        row=con.execute('SELECT * FROM upload_jobs WHERE asset_id=?',(asset_id,)).fetchone()
        if row is None or row['lease_token']!=token or (row['lease_until'] or 0)<=self.clock(): raise RepositoryError('UPLOAD_LEASE_LOST')
        asset=self._asset(con,asset_id)
        if asset['version']!=version or row['expected_version']!=version: raise RepositoryError('UPLOAD_ASSET_VERSION_CHANGED')
        return asset

    def heartbeat(self,asset_id,token):
        with self.repository.transaction() as con:
            row=con.execute('SELECT * FROM upload_jobs WHERE asset_id=?',(asset_id,)).fetchone()
            if not row or row['lease_token']!=token or (row['lease_until'] or 0)<=self.clock(): raise RepositoryError('UPLOAD_LEASE_LOST')
            con.execute('UPDATE upload_jobs SET lease_until=? WHERE asset_id=?',(self.clock()+60,asset_id))

    def begin(self,asset,token):
        with self.repository.transaction() as con:
            asset=self._valid(con,asset['asset_id'],token,asset['version']); attempt_id=uuid4().hex
            base=f"{self.prefix}/scopes/{asset['owner_scope']}/epochs/{asset['owner_epoch']}/assets/{asset['asset_id']}/attempts/{attempt_id}"
            image_key=base+'/image.png'; manifest_key=base+'/manifest.json'
            manifest={'schema_version':1,'asset_id':asset['asset_id'],'asset_version':asset['version'],
                'owner_scope':asset['owner_scope'],'owner_epoch':asset['owner_epoch'],'sha256':asset['sha256'],'bytes':asset['bytes'],
                'width':asset['width'],'height':asset['height'],'mode':asset['mode'],'transparent':bool(asset['transparent']),
                'purpose':asset['purpose'],'style_id':asset['style_id'],'semantic':json.loads(asset['semantic_json']),
                'quality_status':asset['quality_status'],'image_key':image_key,'attempt_id':attempt_id,
                'visibility':asset['visibility'],'reuse_scope':asset['reuse_scope'],'share_approved':bool(asset['share_approved'])}
            raw=canonical(manifest); sha=hashlib.sha256(raw.encode()).hexdigest()
            con.execute('''INSERT INTO upload_attempts(attempt_id,asset_id,asset_version,owner_scope,owner_epoch,lease_token,
                image_key,manifest_key,image_sha,manifest_sha,manifest_json,phase,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                (attempt_id,asset['asset_id'],asset['version'],asset['owner_scope'],asset['owner_epoch'],token,image_key,manifest_key,asset['sha256'],sha,raw,'PREPARING',self.clock()))
            con.execute('UPDATE upload_jobs SET current_attempt=?,attempts=attempts+1 WHERE asset_id=?',(attempt_id,asset['asset_id']))
            return dict(con.execute('SELECT * FROM upload_attempts WHERE attempt_id=?',(attempt_id,)).fetchone())

    def phase(self,attempt,phase):
        with self.repository.transaction() as con:
            self._valid(con,attempt['asset_id'],attempt['lease_token'],attempt['asset_version'])
            con.execute('UPDATE upload_attempts SET phase=? WHERE attempt_id=?',(phase,attempt['attempt_id']))

    def publish(self,attempt,image_version,manifest_version):
        with self.repository.transaction() as con:
            self._valid(con,attempt['asset_id'],attempt['lease_token'],attempt['asset_version'])
            con.execute("UPDATE upload_attempts SET phase='SYNCED',writer_finished=1,image_version=?,manifest_version=? WHERE attempt_id=?",(image_version,manifest_version,attempt['attempt_id']))
            con.execute('INSERT INTO remote_heads VALUES(?,?,?,?) ON CONFLICT(asset_id) DO UPDATE SET asset_version=excluded.asset_version,attempt_id=excluded.attempt_id,synced_at=excluded.synced_at',
                (attempt['asset_id'],attempt['asset_version'],attempt['attempt_id'],self.clock()))
            con.execute("UPDATE upload_jobs SET status='SYNCED',lease_token=NULL,lease_until=NULL,last_error=NULL WHERE asset_id=?",(attempt['asset_id'],))

    def failed(self,attempt,error,*,finished):
        with self.repository.transaction() as con:
            con.execute('UPDATE upload_attempts SET writer_finished=?,last_error=? WHERE attempt_id=?',(int(finished),getattr(error,'code',type(error).__name__),attempt['attempt_id']))
            row=con.execute('SELECT * FROM upload_jobs WHERE asset_id=?',(attempt['asset_id'],)).fetchone()
            if row and row['lease_token']==attempt['lease_token']:
                retry=bool(getattr(error,'retryable',False)) and row['attempts']<5
                delay=min(60,2**row['attempts'])+self.jitter()
                con.execute('UPDATE upload_jobs SET status=?,next_attempt=?,lease_token=NULL,lease_until=NULL,last_error=? WHERE asset_id=?',
                    ('RETRY' if retry else 'FAILED',self.clock()+delay,getattr(error,'code',type(error).__name__),attempt['asset_id']))

    def begin_scope_delete(self,scope_id,deletion_id):
        scope=self.repository.delete_scope(scope_id,deletion_id)
        with self.repository.transaction() as con:
            old=con.execute('SELECT * FROM storage_deletions WHERE scope_id=?',(scope_id,)).fetchone()
            if old and old['deletion_id']!=scope['deletion_id']: raise RepositoryError('DELETION_ID_CONFLICT')
            key=f"{self.prefix}/tombstones/{scope_id}/{scope['lifecycle_epoch']}/{scope['deletion_id']}.json"
            con.execute("INSERT OR IGNORE INTO storage_deletions VALUES(?,?,?,'PENDING_RECONCILIATION',?,?,NULL)",
                (scope_id,scope['deletion_id'],scope['lifecycle_epoch'],key,self.clock()))
            con.execute("UPDATE upload_jobs SET status='CANCELLED',lease_token=NULL,lease_until=NULL WHERE asset_id IN (SELECT asset_id FROM media_assets WHERE owner_scope=?)",(scope_id,))
            con.execute('DELETE FROM remote_heads WHERE asset_id IN (SELECT asset_id FROM media_assets WHERE owner_scope=?)',(scope_id,))
            return dict(con.execute('SELECT * FROM storage_deletions WHERE scope_id=?',(scope_id,)).fetchone())


class UploadWorker:
    def __init__(self,store:UploadStore,transport):
        self.store,self.transport=store,transport
        if transport.config.prefix!=store.prefix: raise ValueError('Storage namespace mismatch')

    def tick(self):
        import threading
        self.store.synchronize(); claimed=self.store.claim()
        if not claimed: return 'IDLE'
        asset,token=claimed; attempt=self.store.begin(asset,token); finished=False
        stop=threading.Event()
        def beat():
            while not stop.wait(15):
                try:self.store.heartbeat(asset['asset_id'],token)
                except RepositoryError:return
        thread=threading.Thread(target=beat,daemon=True);thread.start()
        try:
            self.transport.check_private()
            data=self.store.assets._path(asset['file_path']).read_bytes()
            if len(data)!=asset['bytes'] or hashlib.sha256(data).hexdigest()!=asset['sha256']: raise RepositoryError('LOCAL_CONTENT_CHANGED')
            self.store.phase(attempt,'IMAGE_SUBMITTING')
            image_version=self.transport.put(attempt['image_key'],data,'image/png')
            self.store.phase(attempt,'MANIFEST_SUBMITTING')
            manifest_version=self.transport.put(attempt['manifest_key'],attempt['manifest_json'].encode(),'application/json')
            finished=True
            self.store.publish(attempt,image_version,manifest_version)
            return 'SYNCED'
        except (StorageError,RepositoryError,OSError) as error:
            # An exception before any PUT is known not to have started remote writes.
            with self.store.repository.connection() as con: phase=con.execute('SELECT phase FROM upload_attempts WHERE attempt_id=?',(attempt['attempt_id'],)).fetchone()[0]
            self.store.failed(attempt,error,finished=finished or phase=='PREPARING' or (isinstance(error,StorageError) and not error.uncertain and not error.retryable))
            return 'DEFERRED' if getattr(error,'retryable',False) else 'FAILED'
        finally:stop.set();thread.join(timeout=1)

    def reconcile_attempt(self,attempt_id):
        with self.store.repository.connection() as con:
            row=con.execute('SELECT * FROM upload_attempts WHERE attempt_id=?',(attempt_id,)).fetchone()
            if not row:raise RepositoryError('UPLOAD_ATTEMPT_NOT_FOUND',404)
            attempt=dict(row)
            active=con.execute('SELECT lease_token,lease_until FROM upload_jobs WHERE asset_id=?',(attempt['asset_id'],)).fetchone()
            if active and active['lease_token']==attempt['lease_token'] and (active['lease_until'] or 0)>self.store.clock():return False
        if attempt['writer_finished']:return True
        if attempt['phase']=='PREPARING':
            with self.store.repository.transaction() as con:con.execute('UPDATE upload_attempts SET writer_finished=1 WHERE attempt_id=? AND phase=?',(attempt_id,'PREPARING'))
            return True
        # Unique keys plus one SDK PUT (no hidden retries) identify the one outstanding write.
        key=attempt['manifest_key'] if attempt['phase']=='MANIFEST_SUBMITTING' else attempt['image_key']
        raw=attempt['manifest_json'].encode(); sha=attempt['manifest_sha']
        if key==attempt['image_key']:sha=attempt['image_sha'];size=json.loads(attempt['manifest_json'])['bytes']
        else:size=len(raw)
        try:self.transport.confirm(key,sha,size)
        except StorageError:return False  # Missing is not proof that an old request cannot finish later.
        with self.store.repository.transaction() as con:con.execute('UPDATE upload_attempts SET writer_finished=1 WHERE attempt_id=? AND phase=?',(attempt_id,attempt['phase']))
        return True

    def delete_scope_remote(self,scope_id):
        self.transport.check_private()
        with self.store.repository.connection() as con:
            deletion=con.execute('SELECT * FROM storage_deletions WHERE scope_id=?',(scope_id,)).fetchone()
            if not deletion:raise RepositoryError('DELETION_NOT_REGISTERED')
            deletion=dict(deletion);attempts=[dict(row) for row in con.execute('SELECT * FROM upload_attempts WHERE owner_scope=?',(scope_id,))]
        journal=canonical({'scope_id':scope_id,'epoch':deletion['scope_epoch'],'deletion_id':deletion['deletion_id'],'state':'REVOKED'}).encode()
        self.transport.put(deletion['journal_key'],journal,'application/json')
        for attempt in attempts:
            if not attempt['writer_finished'] and not self.reconcile_attempt(attempt['attempt_id']):return 'PENDING_RECONCILIATION'
        for attempt in attempts:
            self.transport.erase_versions(attempt['image_key']);self.transport.erase_versions(attempt['manifest_key'])
        # This is remote cleanup only. Local artifacts/generation attempts and provider replicas may still need reconciliation.
        with self.store.repository.transaction() as con:con.execute("UPDATE storage_deletions SET state='REMOTE_CLEANED',last_error=NULL WHERE scope_id=?",(scope_id,))
        return 'REMOTE_CLEANED'


def main():
    from app.image_manager.repository import MediaRepository
    from app.image_manager.compose import AssetStore
    from app.image_manager.storage import StorageConfig,S3Storage
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',type=Path,required=True);parser.add_argument('--assets',type=Path,required=True)
    parser.add_argument('--once',action='store_true');args=parser.parse_args()
    config=StorageConfig.from_environment();repo=MediaRepository(args.database);assets=AssetStore(repo,args.assets)
    store=UploadStore(repo,assets,prefix=config.prefix);transport=S3Storage(config);worker=UploadWorker(store,transport)
    try:
        while True:
            status=worker.tick();print(json.dumps({'status':status}),flush=True)
            with repo.connection() as con:
                pending=[row[0] for row in con.execute("SELECT scope_id FROM storage_deletions WHERE state!='REMOTE_CLEANED'")]
                orphaned=[row[0] for row in con.execute('SELECT attempt_id FROM upload_attempts WHERE writer_finished=0')]
            for attempt in orphaned:worker.reconcile_attempt(attempt)
            for scope in pending:
                try:worker.delete_scope_remote(scope)
                except StorageError:pass  # Keep the durable deletion pending; never declare local deletion complete.
            if args.once:break
            time.sleep(2)
    except KeyboardInterrupt:pass
    finally:transport.close()


if __name__=='__main__':main()
