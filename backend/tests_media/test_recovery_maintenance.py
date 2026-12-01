import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest
from app.image_manager.file_guard import asset_guard
from app.image_manager.orphan_files import safe_asset_path
from app.image_manager.recovery import RecoveryService
from app.image_manager.repository import RepositoryError
from test_generation_lifecycle import runtime,png
from test_storage_races import storage


def orphan(r,name='orphan'):
    item=r['assets'].write_output(name,'image',png())
    path=r['assets']._path(item['file_path']);os.utime(path,(1,1))
    return path


def test_scan_does_not_move_and_apply_preserves_registered_fresh_and_inflight(storage):
    r,asset,store,remote,worker=storage;service=RecoveryService(store)
    loose=orphan(r);active=orphan(r,'inflight');fresh=r['assets'].write_output('fresh','image',png())
    with r['repository'].transaction() as con:
        con.execute("INSERT INTO generation_attempts(attempt_id,job_id,prompt_id,graph_hash,payload_json,status,created_at) VALUES(?,?,?,'hash','{}','POSTPROCESSING',0)",('inflight',asset['job_id'],'prompt_inflight'))
    plan=service.files.scan('operator')
    assert len(plan['candidates'])==1 and loose.is_file() and plan['files_moved']==0
    result=service.files.quarantine(plan['scan_id'],'operator')
    assert result[0]['status']=='QUARANTINED' and not loose.exists()
    assert service.files.path(plan['candidates'][0]['quarantine_path']).is_file()
    assert active.is_file() and r['assets']._path(asset['file_path']).is_file() and r['assets']._path(fresh['file_path']).is_file()
    assert service.files.quarantine(plan['scan_id'],'operator')==result


@pytest.mark.parametrize('change',['bytes','reference'])
def test_scan_to_apply_rechecks_changes_and_new_references(storage,change):
    r,asset,store,_,_=storage;service=RecoveryService(store);path=orphan(r)
    plan=service.files.scan('operator')
    if change=='bytes':path.write_bytes(b'changed')
    else:
        with r['repository'].transaction() as con:con.execute('UPDATE media_assets SET file_path=? WHERE asset_id=?',(path.relative_to(r['assets'].directory).as_posix(),asset['asset_id']))
    status=service.files.quarantine(plan['scan_id'],'operator')[0]['status']
    assert status==('RECOVERY_FILE_CHANGED' if change=='bytes' else 'RECOVERY_FILE_NOW_REFERENCED')
    assert path.is_file()


def test_crash_after_move_is_reconciled_from_durable_ledger(storage):
    r,_,store,_,_=storage;service=RecoveryService(store);source=orphan(r)
    plan=service.files.scan('operator');item=plan['candidates'][0];target=service.files.path(item['quarantine_path'])
    with r['repository'].transaction() as con:con.execute("UPDATE recovery_files SET status='MOVING' WHERE candidate_id=?",(item['candidate_id'],))
    target.parent.mkdir(parents=True);source.rename(target)
    reopened=RecoveryService(store)
    assert reopened.files.reconcile('operator')[0]['status']=='QUARANTINED'
    assert target.is_file() and not source.exists()


def test_asset_guard_is_reentrant_and_excludes_another_process(storage):
    r,_,store,_,_=storage
    with asset_guard(r['assets'].directory):
        with asset_guard(r['assets'].directory):pass
        result=subprocess.run([sys.executable,'-c',
            "import sys;from app.image_manager.file_guard import asset_guard;from app.image_manager.repository import RepositoryError\ntry:\n with asset_guard(sys.argv[1],timeout=.15):print('UNEXPECTED')\nexcept RepositoryError as e:print(e.code)",str(r['assets'].directory)],capture_output=True,text=True,timeout=10)
        assert result.returncode==0 and result.stdout.strip()=='ASSET_MAINTENANCE_BUSY'
    with asset_guard(r['assets'].directory):pass


def staged(storage,tmp_path):
    r,asset,store,remote,worker=storage;service=RecoveryService(store,remote)
    source=tmp_path/'backup-assets';path=source/asset['file_path'];path.parent.mkdir(parents=True);path.write_bytes(r['assets']._path(asset['file_path']).read_bytes())
    backup=service.backup(tmp_path/'backup.sqlite');stage=tmp_path/'staging.sqlite'
    service.restore_backup_to_staging(tmp_path/'backup.sqlite',stage,backup['sha256'])
    return service,source,stage


def test_staging_activation_reattaches_bytes_and_preserves_current_policy(storage,tmp_path):
    r,asset,store,_,_=storage;service,source,stage=staged(storage,tmp_path)
    r['assets']._path(asset['file_path']).unlink()
    result=service.activate_staged_asset(stage,source,asset['asset_id'],'operator')
    assert result['status']=='CURRENT_POLICY_PRESERVED' and not result['cache_already_present']
    with r['repository'].connection() as con:
        current=dict(con.execute('SELECT * FROM media_assets WHERE asset_id=?',(asset['asset_id'],)).fetchone())
        assert (current['visibility'],current['quality_status'],current['version'])==(asset['visibility'],asset['quality_status'],asset['version'])
        assert r['assets']._path(current['file_path']).is_file()
        assert con.execute("SELECT count(*) FROM recovery_events WHERE kind='STAGED_ASSET_REATTACHED'").fetchone()[0]==1
    with sqlite3.connect(stage) as con:assert con.execute('SELECT lifecycle FROM media_assets').fetchone()[0]=='BLOCKED'


@pytest.mark.parametrize('change',['delete','block','version','principal','auth_epoch','unknown'])
def test_stale_backup_cannot_restore_revoked_or_unmapped_assets(storage,tmp_path,change):
    r,asset,store,_,_=storage;service,source,stage=staged(storage,tmp_path)
    if change=='delete':r['repository'].delete_scope('scope_a','recovery_delete')
    else:
        with r['repository'].transaction() as con:
            if change=='block':con.execute("UPDATE media_assets SET lifecycle='BLOCKED'")
            elif change=='version':con.execute('UPDATE media_assets SET version=version+1')
            elif change=='principal':con.execute("UPDATE scopes SET principal_id='someone_else'")
            elif change=='auth_epoch':con.execute('UPDATE scopes SET auth_epoch=auth_epoch+1')
            else:con.execute('DELETE FROM media_assets')
    with pytest.raises(RepositoryError):service.activate_staged_asset(stage,source,asset['asset_id'],'operator')
    with r['repository'].connection() as con:assert con.execute("SELECT count(*) FROM recovery_events WHERE kind='STAGED_ACTIVATION_DENIED'").fetchone()[0]==1


def test_staging_cannot_be_its_own_current_authority_and_paths_cannot_escape(storage,tmp_path):
    r,asset,store,_,_=storage;service,source,stage=staged(storage,tmp_path)
    from app.image_manager.repository import MediaRepository
    from app.image_manager.compose import AssetStore
    from app.workers.upload import UploadStore
    repo=MediaRepository(stage);staged_service=RecoveryService(UploadStore(repo,AssetStore(repo,tmp_path/'staged-output')))
    other=tmp_path/'another-staging.sqlite';other.write_bytes(stage.read_bytes())
    with pytest.raises(RepositoryError,match='STAGING_CANNOT'):staged_service.activate_staged_asset(other,source,asset['asset_id'],'operator')
    with pytest.raises(RepositoryError):safe_asset_path(r['assets'].directory,'../../outside.png')


def test_policy_revocation_during_restore_io_prevents_registration(storage,tmp_path,monkeypatch):
    r,asset,store,_,_=storage;service,source,stage=staged(storage,tmp_path)
    r['assets']._path(asset['file_path']).unlink();write=r['assets'].write_output
    def revoke(*args,**kwargs):
        output=write(*args,**kwargs);r['repository'].delete_scope('scope_a','delete_during_activation');return output
    monkeypatch.setattr(r['assets'],'write_output',revoke)
    with pytest.raises(RepositoryError):service.activate_staged_asset(stage,source,asset['asset_id'],'operator')
    with r['repository'].connection() as con:assert con.execute('SELECT file_path FROM media_assets').fetchone()[0]==asset['file_path']


def test_manifest_rebuild_requires_trusted_ledger_and_current_scope(storage):
    r,asset,store,remote,worker=storage;assert worker.tick()=='SYNCED';service=RecoveryService(store,remote)
    raw=next(value[0] for key,value in remote.objects.items() if key.endswith('manifest.json'))
    identifier=service.quarantine_manifest(raw)
    with r['repository'].transaction() as con:con.execute('DELETE FROM remote_heads')
    assert service.rebuild_manifest_index(identifier,'operator')['status']=='REMOTE_HEAD_REBUILT'
    unknown=json.loads(raw);unknown['attempt_id']='untrusted';other=service.quarantine_manifest(json.dumps(unknown).encode())
    with pytest.raises(RepositoryError,match='TRUSTED_MANIFEST'):service.rebuild_manifest_index(other,'operator')
    r['repository'].delete_scope('scope_a','manifest_restore_delete')
    with pytest.raises(RepositoryError):service.rebuild_manifest_index(identifier,'operator')
