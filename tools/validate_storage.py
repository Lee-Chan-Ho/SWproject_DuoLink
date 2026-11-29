"""T043 readiness/isolated S3 trial. Only --run contacts S3; never uses the GPU.

The real trial writes synthetic data under a unique validation prefix, removes
only its own known image/manifest versions and retains its deletion tombstone.
"""
import argparse
from dataclasses import replace
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import time
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from PIL import Image
from app.image_manager.repository import MediaRepository
from app.image_manager.compose import AssetStore
from app.image_manager.recovery import RecoveryService
from app.image_manager.storage import S3Storage,StorageConfig,StorageError
from app.media_api.schemas import RegisterScope
from app.workers.upload import UploadStore,UploadWorker


def readiness():
    return {'s3_enabled':os.getenv('DUOLINK_STORAGE')=='s3','bucket_configured':bool(os.getenv('DUOLINK_S3_BUCKET')),
        'region_configured':bool(os.getenv('DUOLINK_S3_REGION')),'remote_requests_sent':0,'gpu_used':False}


class Clock:
    offset=0
    def __call__(self):return time.time()+self.offset


class LoseManifestResponse:
    def __init__(self,transport):self.transport=transport;self.once=True
    def __getattr__(self,key):return getattr(self.transport,key)
    def put(self,key,data,content_type):
        version=self.transport.put(key,data,content_type)
        if self.once and key.endswith('/manifest.json'):
            self.once=False;raise StorageError('INJECTED_RESPONSE_LOSS_AFTER_CONFIRMED_PUT',retryable=True,uncertain=True)
        return version


def run_validation(config,output,*,factory=S3Storage):
    run_id=uuid4().hex;config=replace(config,prefix=config.prefix+'-validation-'+run_id)
    folder=Path(output).resolve()/run_id;folder.mkdir(parents=True,exist_ok=False)
    report={'run_id':run_id,'status':'RUNNING','gpu_used':False,'synthetic_data_only':True,'prefix':config.prefix,'cases':[]}
    def save(): (folder/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    save();transport=None
    try:
        repo=MediaRepository(folder/'media.sqlite');assets=AssetStore(repo,folder/'assets');clock=Clock()
        scope='storage_validation_'+run_id;asset_id='storage_fixture_'+run_id
        repo.register_scope(RegisterScope(scope_id=scope,kind='SESSION',principal_id='validation_principal_'+run_id))
        stream=io.BytesIO();Image.new('RGB',(8,8),(110,150,170)).save(stream,format='PNG');data=stream.getvalue()
        item=assets.write_output('fixture'+run_id,'image',data,expected_size=(8,8));sha=hashlib.sha256(data).hexdigest()
        with repo.transaction() as con:
            con.execute('''INSERT INTO media_assets(asset_id,owner_scope,owner_epoch,purpose,intent_hash,semantic_json,style_id,
                file_path,sha256,bytes,width,height,mode,quality_status,reuse_scope) VALUES(?,?,1,'BACKGROUND',?,'{}','synthetic-validation-v1',?,?,?,?,?,'RGB','ACCEPTED','OWNER')''',
                (asset_id,scope,sha,item['file_path'],sha,len(data),8,8))
        store=UploadStore(repo,assets,prefix=config.prefix,clock=clock,jitter=lambda:0)
        transport=factory(config);fault=LoseManifestResponse(transport);worker=UploadWorker(store,fault)
        if worker.tick()!='DEFERRED':raise RuntimeError('EXPECTED_INJECTED_RESPONSE_LOSS')
        with repo.connection() as con:
            attempt=dict(con.execute('SELECT * FROM upload_attempts').fetchone())
            if con.execute('SELECT count(*) FROM remote_heads').fetchone()[0]:raise RuntimeError('PARTIAL_UPLOAD_PUBLISHED')
        report['cases'].append('response_loss_does_not_publish');save()
        repo=MediaRepository(folder/'media.sqlite');assets=AssetStore(repo,folder/'assets');clock.offset=10
        store=UploadStore(repo,assets,prefix=config.prefix,clock=clock,jitter=lambda:0);worker=UploadWorker(store,transport)
        if not worker.reconcile_attempt(attempt['attempt_id']) or worker.tick()!='SYNCED':raise RuntimeError('RESTART_RECONCILIATION_FAILED')
        with repo.connection() as con:
            attempts=[dict(row) for row in con.execute('SELECT * FROM upload_attempts')]
            if len({row['image_key'] for row in attempts})!=2:raise RuntimeError('RETRY_KEY_REUSED')
        report['cases'].append('restart_uses_unique_attempt_keys');save()
        path=assets._path(item['file_path'])
        if not path.is_relative_to(folder/'assets'):raise RuntimeError('VALIDATION_LOCAL_PATH_INVALID')
        path.unlink()  # Only the known synthetic local fixture; never a recursive deletion.
        restored=RecoveryService(store,transport).restore_cache(asset_id,scope,1)
        if hashlib.sha256(assets._path(restored).read_bytes()).hexdigest()!=sha:raise RuntimeError('RESTORE_HASH_FAILED')
        report['cases'].append('private_versioned_restore');save()
        store.begin_scope_delete(scope,'validation_delete_'+run_id)
        if worker.delete_scope_remote(scope)!='REMOTE_CLEANED':raise RuntimeError('REMOTE_DELETE_UNCONFIRMED')
        for attempt in attempts:
            for key in ('image_key','manifest_key'):
                try:transport.confirm(attempt[key],attempt['image_sha'] if key=='image_key' else attempt['manifest_sha'],len(data) if key=='image_key' else len(attempt['manifest_json'].encode()))
                except StorageError as error:
                    if error.code not in ('404','NoSuchKey','NotFound','NoSuchVersion'):raise
                else:raise RuntimeError('REMOTE_OBJECT_STILL_PRESENT')
        report['cases'].append('scope_fence_and_known_version_cleanup')
        report.update(status='PASSED',retained_deletion_tombstone=True,attempt_count=len(attempts));save()
        return report
    except Exception as error:
        report.update(status='FAILED',error=getattr(error,'code',str(error) if isinstance(error,RuntimeError) else type(error).__name__))
        save();raise
    finally:
        if transport:transport.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',action='store_true',help='Contact configured private S3; upload and clean up own isolated trial objects')
    parser.add_argument('--output',type=Path,default=ROOT/'.local/storage-validation');args=parser.parse_args()
    if not args.run:print(json.dumps({'status':'READINESS_ONLY',**readiness()},indent=2));return 0
    if not all(readiness()[key] for key in ('s3_enabled','bucket_configured','region_configured')):
        print(json.dumps({'status':'NOT_RUN','code':'EXPLICIT_S3_CONFIGURATION_REQUIRED',**readiness()}));return 2
    try:report=run_validation(StorageConfig.from_environment(),args.output)
    except Exception:
        print(json.dumps({'status':'FAILED','code':'SEE_ISOLATED_RESULT_JSON','output_directory':str(args.output)}));return 1
    print(json.dumps({'status':report['status'],'run_id':report['run_id'],'cases':report['cases']}));return 0


if __name__=='__main__':raise SystemExit(main())
