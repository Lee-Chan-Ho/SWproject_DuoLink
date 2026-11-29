"""Offline remote-write races: no credentials, network or GPU are used."""
import hashlib
import json
import sqlite3
from types import SimpleNamespace

import pytest
from botocore.stub import Stubber
import boto3

from app.image_manager.storage import StorageConfig,S3Storage,StorageError
from app.image_manager.recovery import RecoveryService
from app.image_manager.repository import MediaRepository,RepositoryError
from app.media_api.assets import AssetQueries
from app.media_api.schemas import RegisterScope
from app.workers.upload import UploadStore,UploadWorker
from test_generation_lifecycle import runtime,accept_fixture


class MemoryTransport:
    config=SimpleNamespace(prefix='duolink-private')
    def __init__(self):self.objects={};self.calls=[];self.hook=None
    def check_private(self):pass
    def put(self,key,data,content_type):
        self.calls.append(key);version=str(len(self.calls));self.objects[key]=(data,version)
        if self.hook:self.hook(key)
        return version
    def confirm(self,key,sha,size,version=None):
        if key not in self.objects:raise StorageError('NoSuchKey')
        raw,current=self.objects[key]
        if hashlib.sha256(raw).hexdigest()!=sha or len(raw)!=size or (version and current!=version):raise StorageError('REMOTE_CONTENT_MISMATCH')
        return current
    def read(self,key,sha,*,version=None,limit=32*1024*1024):
        raw=self.objects[key][0];self.confirm(key,sha,len(raw),version)
        assert len(raw)<=limit
        return raw
    def erase_versions(self,key):self.objects.pop(key,None)


@pytest.fixture
def storage(runtime):
    r=runtime;job=r['commit'](r['prepare']())[0];worker=r['worker']();worker.tick();worker.tick()
    store=UploadStore(r['repository'],r['assets'],clock=r['clock'],jitter=lambda:0)
    assert UploadWorker(store,MemoryTransport()).tick()=='IDLE'  # Unreviewed results never upload.
    asset=accept_fixture(r,job);remote=MemoryTransport()
    return r,asset,store,remote,UploadWorker(store,remote)


def state(store):
    with store.repository.connection() as con:
        return dict(con.execute('SELECT * FROM upload_jobs').fetchone()),[dict(row) for row in con.execute('SELECT * FROM upload_attempts ORDER BY rowid')]


def test_both_objects_required_and_missing_cache_restores(storage):
    r,asset,store,remote,worker=storage
    assert worker.tick()=='SYNCED' and len(remote.calls)==2
    queries=AssetQueries(r['repository'],r['assets'],RecoveryService(store,remote))
    original=r['assets']._path(asset['file_path']);original.unlink()
    restored=queries.content(asset['asset_id'],'scope_a',1)
    assert restored.is_file() and hashlib.sha256(restored.read_bytes()).hexdigest()==asset['sha256']
    assert queries.info(asset['asset_id'],'scope_a',1)['owner']['sync_status']=='SYNCED'


def test_manifest_response_loss_retries_with_distinct_keys_after_restart(storage):
    r,asset,store,remote,worker=storage
    def lose(key):
        if key.endswith('manifest.json'):raise StorageError('Timeout',retryable=True,uncertain=True)
    remote.hook=lose
    assert worker.tick()=='DEFERRED'
    job,attempts=state(store);assert job['status']=='RETRY' and not attempts[0]['writer_finished']
    with r['repository'].connection() as con:assert con.execute('SELECT count(*) FROM remote_heads').fetchone()[0]==0
    reopened=MediaRepository(r['repository'].path)
    store=UploadStore(reopened,r['assets'],clock=r['clock'],jitter=lambda:0);worker=UploadWorker(store,remote)
    assert worker.reconcile_attempt(attempts[0]['attempt_id'])
    r['clock'].now+=3;remote.hook=None
    assert worker.tick()=='SYNCED'
    _,attempts=state(store)
    assert len({a['image_key'] for a in attempts})==2


def test_version_change_after_both_writes_cannot_publish(storage):
    r,asset,store,remote,worker=storage
    def change(key):
        if key.endswith('manifest.json'):
            with r['repository'].transaction() as con:con.execute('UPDATE media_assets SET version=version+1 WHERE asset_id=?',(asset['asset_id'],))
    remote.hook=change
    assert worker.tick()=='FAILED'
    with r['repository'].connection() as con:assert con.execute('SELECT count(*) FROM remote_heads').fetchone()[0]==0
    remote.hook=None
    assert worker.tick()=='SYNCED'


def test_live_writer_is_not_reconciled_and_expired_preparing_is_safe(storage):
    r,asset,store,remote,worker=storage
    store.synchronize();claimed,token=store.claim();attempt=store.begin(claimed,token)
    assert not worker.reconcile_attempt(attempt['attempt_id'])
    r['clock'].now+=61
    assert worker.reconcile_attempt(attempt['attempt_id'])
    assert worker.tick()=='SYNCED'
    with pytest.raises(RepositoryError,match='LEASE_LOST'):store.publish(attempt,'old','old')


def test_late_write_blocks_delete_until_reconciled(storage):
    r,asset,store,remote,worker=storage
    store.synchronize();claimed,token=store.claim();attempt=store.begin(claimed,token);store.phase(attempt,'IMAGE_SUBMITTING')
    store.begin_scope_delete('scope_a','delete_storage')
    assert worker.delete_scope_remote('scope_a')=='PENDING_RECONCILIATION'
    data=r['assets']._path(asset['file_path']).read_bytes();remote.put(attempt['image_key'],data,'image/png')
    assert worker.delete_scope_remote('scope_a')=='REMOTE_CLEANED'
    assert attempt['image_key'] not in remote.objects
    assert worker.tick()=='IDLE'
    with pytest.raises(RepositoryError):RecoveryService(store,remote).restore_cache(asset['asset_id'],'scope_a',1)


def test_delete_during_manifest_write_prevents_registration(storage):
    r,asset,store,remote,worker=storage
    remote.hook=lambda key:store.begin_scope_delete('scope_a','delete_during_put') if key.endswith('manifest.json') else None
    assert worker.tick()=='FAILED'
    remote.hook=None
    assert worker.delete_scope_remote('scope_a')=='REMOTE_CLEANED'
    assert not any('/attempts/' in key for key in remote.objects)


def test_unknown_manifest_and_backup_never_restore_live_identity(storage,tmp_path):
    r,asset,store,remote,worker=storage;assert worker.tick()=='SYNCED'
    recovery=RecoveryService(store,remote)
    before=AssetQueries(r['repository'],r['assets']).info(asset['asset_id'],'scope_a',1)
    raw=json.dumps({'schema_version':1,'asset_id':'unknown','owner_scope':'intruder'}).encode()
    assert recovery.quarantine_manifest(raw)==recovery.quarantine_manifest(raw)
    with r['repository'].connection() as con:assert not con.execute("SELECT 1 FROM media_assets WHERE asset_id='unknown'").fetchone()
    backup=recovery.backup(tmp_path/'backup.sqlite')
    result=recovery.restore_backup_to_staging(tmp_path/'backup.sqlite',tmp_path/'staging.sqlite',backup['sha256'])
    assert result['state']=='QUARANTINED'
    with sqlite3.connect(tmp_path/'staging.sqlite') as con:
        assert con.execute('SELECT count(*) FROM remote_heads').fetchone()[0]==0
        assert con.execute("SELECT count(*) FROM media_assets WHERE lifecycle='ACTIVE'").fetchone()[0]==0
    assert AssetQueries(r['repository'],r['assets']).info(asset['asset_id'],'scope_a',1)==before


def test_public_projection_excludes_owner_provenance_and_pending_quality(storage):
    r,asset,store,remote,worker=storage
    r['repository'].register_scope(RegisterScope(scope_id='scope_b',kind='SESSION',principal_id='principal_b'))
    with r['repository'].transaction() as con:con.execute("UPDATE media_assets SET visibility='PUBLIC',share_approved=1,reuse_scope='PUBLIC' WHERE asset_id=?",(asset['asset_id'],))
    queries=AssetQueries(r['repository'],r['assets']);public=queries.info(asset['asset_id'],'scope_b',1)
    assert set(public)=={'asset_id','purpose','width','height','style_id','rendering_tags','content_path',
                         'version','visibility','scene_rules'}
    assert public['version']==asset['version'] and public['visibility']=='PUBLIC'
    assert set(public['scene_rules'])=={'location_id','time_of_day','characters','event_id','ending_id'}
    with r['repository'].connection() as con:
        semantic=json.loads(con.execute('SELECT semantic_json FROM media_assets WHERE asset_id=?',(asset['asset_id'],)).fetchone()[0])
    assert public['scene_rules']=={key:semantic[key] for key in public['scene_rules']}
    assert all(key not in public for key in ('owner','owner_scope','owner_epoch','principal_id',
                                            'generation','parameters','prompt','file_path','sha256'))
    assert 'owner' in queries.info(asset['asset_id'],'scope_a',1)
    with r['repository'].transaction() as con:con.execute("UPDATE media_assets SET quality_status='REVIEW_PENDING' WHERE asset_id=?",(asset['asset_id'],))
    with pytest.raises(RepositoryError):queries.info(asset['asset_id'],'scope_b',1)


def test_s3_requires_private_versioned_bucket_without_network():
    client=boto3.client('s3',region_name='us-east-1',aws_access_key_id='offline',aws_secret_access_key='offline')
    storage=S3Storage(StorageConfig('duolink-test','us-east-1'),client)
    with Stubber(client) as stub:
        stub.add_response('get_public_access_block',{'PublicAccessBlockConfiguration':{'BlockPublicAcls':True,'IgnorePublicAcls':True,'BlockPublicPolicy':True,'RestrictPublicBuckets':True}},{'Bucket':'duolink-test'})
        stub.add_response('get_bucket_versioning',{'Status':'Suspended'},{'Bucket':'duolink-test'})
        with pytest.raises(StorageError,match='VERSIONING'):storage.check_private()
    with pytest.raises(StorageError,match='NAMESPACE'):storage.put('outside/image.png',b'data','image/png')
    storage.close()
