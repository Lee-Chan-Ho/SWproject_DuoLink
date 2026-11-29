"""Restore only against trusted current local identity/policy. Unknown manifests stay quarantined."""
import hashlib
import json
from pathlib import Path
import sqlite3
import time
from uuid import uuid4

from app.image_manager.repository import RepositoryError,canonical
from app.image_manager.file_guard import asset_guard
from app.image_manager.orphan_files import OrphanFiles,safe_asset_path


class RecoveryService:
    def __init__(self,upload_store,transport=None):
        self.store,self.transport=upload_store,transport
        self.files=OrphanFiles(upload_store)

    def _event(self,kind,actor,payload):
        with self.store.repository.transaction() as con:self.files.event(con,kind,actor,payload)

    def backup(self,destination:Path):
        destination=Path(destination)
        if destination.resolve()==self.store.repository.path.resolve():raise ValueError('Backup target must differ from source')
        destination.parent.mkdir(parents=True,exist_ok=True)
        with destination.open('xb'):pass
        with self.store.repository.connection() as source,sqlite3.connect(destination) as target:
            source.backup(target)
            if target.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise RepositoryError('BACKUP_INTEGRITY_FAILED')
        sha=hashlib.sha256(destination.read_bytes()).hexdigest()
        self._event('BACKUP_CREATED','local_recovery_operator',{'sha256':sha,'file':destination.name})
        return {'file':str(destination),'sha256':sha}

    def restore_cache(self,asset_id,owner_scope,owner_epoch):
        if self.transport is None:raise RepositoryError('RECOVERY_STORAGE_NOT_CONFIGURED',503)
        repo=self.store.repository
        with repo.connection() as con:
            asset=con.execute('SELECT * FROM media_assets WHERE asset_id=?',(asset_id,)).fetchone()
            self.store.assets._authorized(con,asset,owner_scope,owner_epoch);asset=dict(asset)
            tombstone=con.execute('SELECT 1 FROM storage_deletions WHERE scope_id=?',(asset['owner_scope'],)).fetchone()
            row=con.execute('''SELECT a.* FROM remote_heads h JOIN upload_attempts a ON a.attempt_id=h.attempt_id
                WHERE h.asset_id=? AND h.asset_version=?''',(asset_id,asset['version'])).fetchone()
            if tombstone or not row:raise RepositoryError('RESTORE_NOT_AUTHORIZED')
            attempt=dict(row)
        self.transport.check_private()
        raw=self.transport.read(attempt['manifest_key'],attempt['manifest_sha'],version=attempt['manifest_version'],limit=1024*1024)
        manifest=json.loads(raw)
        if any(manifest.get(key)!=value for key,value in {'schema_version':1,'asset_id':asset_id,'asset_version':asset['version'],
            'owner_scope':asset['owner_scope'],'owner_epoch':asset['owner_epoch'],'sha256':asset['sha256'],'image_key':attempt['image_key'],'attempt_id':attempt['attempt_id']}.items()):
            raise RepositoryError('RESTORE_MANIFEST_MISMATCH')
        data=self.transport.read(attempt['image_key'],asset['sha256'],version=attempt['image_version'])
        with asset_guard(self.store.assets.directory):
            output=self.store.assets.write_output('restore'+uuid4().hex,'image',data,require_alpha=asset['purpose'] in ('CHARACTER','CHARACTER_VARIANT'),expected_size=(asset['width'],asset['height']))
            with repo.transaction() as con:
                current=con.execute('SELECT * FROM media_assets WHERE asset_id=?',(asset_id,)).fetchone()
                self.store.assets._authorized(con,current,owner_scope,owner_epoch)
                if current['version']!=asset['version'] or con.execute('SELECT 1 FROM storage_deletions WHERE scope_id=?',(asset['owner_scope'],)).fetchone():
                    raise RepositoryError('RESTORE_FENCE_CHANGED')
                con.execute('UPDATE media_assets SET file_path=? WHERE asset_id=?',(output['file_path'],asset_id))
                self.files.event(con,'CACHE_RESTORED','asset_recovery',{'asset_id':asset_id,'version':asset['version'],'sha256':asset['sha256']})
        return output['file_path']

    def quarantine_manifest(self,raw:bytes,reason='UNVERIFIED_IDENTITY_OR_DELETION_JOURNAL'):
        if len(raw)>1024*1024:raise ValueError('Manifest limit exceeded')
        value=json.loads(raw)
        if not isinstance(value,dict) or value.get('schema_version')!=1:raise ValueError('Unsupported manifest')
        sha=hashlib.sha256(raw).hexdigest();identifier='quarantine_'+uuid4().hex
        with self.store.repository.transaction() as con:
            con.execute('INSERT OR IGNORE INTO recovery_quarantine VALUES(?,?,?,?,?)',(identifier,sha,canonical(value),reason,time.time()))
            identifier=con.execute('SELECT quarantine_id FROM recovery_quarantine WHERE manifest_sha=?',(sha,)).fetchone()[0]
            self.files.event(con,'MANIFEST_QUARANTINED','local_recovery_operator',{'quarantine_id':identifier,'sha256':sha})
            return identifier

    def restore_backup_to_staging(self,backup:Path,destination:Path,expected_sha:str):
        backup=Path(backup);destination=Path(destination)
        if hashlib.sha256(backup.read_bytes()).hexdigest()!=expected_sha:raise RepositoryError('BACKUP_DIGEST_MISMATCH')
        if destination.resolve() in (backup.resolve(),self.store.repository.path.resolve()):raise ValueError('Use a separate staging destination')
        destination.parent.mkdir(parents=True,exist_ok=True)
        with destination.open('xb'):pass
        with sqlite3.connect(f'{backup.resolve().as_uri()}?mode=ro',uri=True) as source,sqlite3.connect(destination) as target:
            if source.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise RepositoryError('BACKUP_INTEGRITY_FAILED')
            source.backup(target)
            target.execute('CREATE TABLE recovery_staging_marker(backup_sha TEXT NOT NULL)')
            target.execute('INSERT INTO recovery_staging_marker VALUES(?)',(expected_sha,))
            target.execute('CREATE TABLE recovery_staged_assets(asset_id TEXT PRIMARY KEY,asset_json TEXT NOT NULL,scope_json TEXT NOT NULL)')
            target.row_factory=sqlite3.Row
            for row in target.execute('SELECT * FROM media_assets').fetchall():
                scope=target.execute('SELECT * FROM scopes WHERE scope_id=?',(row['owner_scope'],)).fetchone()
                target.execute('INSERT INTO recovery_staged_assets VALUES(?,?,?)',(row['asset_id'],canonical(dict(row)),canonical(dict(scope))))
            # A stale backup is never made authoritative just because it contains owner_id strings.
            target.execute("UPDATE media_assets SET lifecycle='BLOCKED',visibility='PRIVATE',reuse_scope='NONE'")
            target.execute('DELETE FROM remote_heads')
            target.execute("UPDATE generation_intents SET status='CANCELLED',cancel_version=cancel_version+1")
            target.execute("UPDATE generation_jobs SET status='CANCELLED',lease_token=NULL,lease_until=NULL")
            target.execute("UPDATE upload_jobs SET status='CANCELLED',lease_token=NULL,lease_until=NULL")
            target.execute('UPDATE gpu_slot SET job_id=NULL')
            target.commit()
        self._event('BACKUP_STAGED','local_recovery_operator',{'sha256':expected_sha,'file':destination.name})
        return {'file':str(destination),'state':'QUARANTINED','requires_current_identity_and_deletion_journal':True}

    def _current_asset(self,con,asset_id):
        if con.execute("SELECT 1 FROM sqlite_master WHERE name='recovery_staging_marker'").fetchone():raise RepositoryError('STAGING_CANNOT_AUTHORIZE_RECOVERY')
        asset=con.execute('SELECT * FROM media_assets WHERE asset_id=?',(asset_id,)).fetchone()
        if not asset:raise RepositoryError('RECOVERY_AUTHORITY_MISSING',403)
        self.store.assets._authorized(con,asset,asset['owner_scope'],asset['owner_epoch'],accepted=False)
        if asset['quality_status'] not in ('ACCEPTED','REVIEW_PENDING'):raise RepositoryError('RECOVERY_POLICY_DENIED',403)
        if con.execute('SELECT 1 FROM storage_deletions WHERE scope_id=?',(asset['owner_scope'],)).fetchone():raise RepositoryError('RESTORE_NOT_AUTHORIZED',403)
        return dict(asset)

    def activate_staged_asset(self,staging:Path,source_directory:Path,asset_id:str,actor:str):
        """Reattach verified bytes to a CURRENT authorized row. Never restore old rights or scopes."""
        self._event('STAGED_ACTIVATION_REQUESTED',actor,{'asset_id':asset_id})
        try:
            if Path(staging).resolve()==self.store.repository.path.resolve():raise RepositoryError('STAGING_MUST_BE_SEPARATE')
            with sqlite3.connect(f'{Path(staging).resolve().as_uri()}?mode=ro',uri=True) as stage:
                stage.row_factory=sqlite3.Row
                if not stage.execute('SELECT backup_sha FROM recovery_staging_marker').fetchone():raise RepositoryError('STAGING_PROOF_MISSING')
                row=stage.execute('SELECT * FROM recovery_staged_assets WHERE asset_id=?',(asset_id,)).fetchone()
                if not row:raise RepositoryError('STAGED_ASSET_NOT_FOUND',404)
                saved=json.loads(row['asset_json']);saved_scope=json.loads(row['scope_json'])
            with self.store.repository.connection() as con:
                current=self._current_asset(con,asset_id)
                scope=dict(self.store.repository.scope(con,current['owner_scope'],epoch=current['owner_epoch']))
            identity=('asset_id','owner_scope','owner_epoch','version','sha256','bytes','width','height','purpose','style_id','intent_hash','semantic_json','mode','transparent')
            if any(current[key]!=saved[key] for key in identity):raise RepositoryError('RECOVERY_ASSET_IDENTITY_CHANGED')
            if any(scope[key]!=saved_scope[key] for key in ('scope_id','kind','principal_id','auth_epoch','lifecycle_epoch')):raise RepositoryError('RECOVERY_PRINCIPAL_CHANGED')
            # Use the same symlink/junction checks as maintenance, but only read
            # from the explicitly supplied backup asset root.
            source=safe_asset_path(source_directory,saved['file_path'])
            if not 0<current['bytes']<=32*1024*1024 or source.stat().st_size!=current['bytes']:raise RepositoryError('RECOVERY_CONTENT_MISMATCH')
            with source.open('rb') as stream:data=stream.read(current['bytes']+1)
            if len(data)!=current['bytes'] or hashlib.sha256(data).hexdigest()!=current['sha256']:raise RepositoryError('RECOVERY_CONTENT_MISMATCH')
            with asset_guard(self.store.assets.directory):
                # A valid existing cache needs no replacement or extra copies.
                existing=self.store.assets._path(current['file_path'])
                present=existing.is_file() and existing.stat().st_size==current['bytes'] and hashlib.sha256(existing.read_bytes()).hexdigest()==current['sha256']
                output=None if present else self.store.assets.write_output('restore'+uuid4().hex,'image',data,
                    require_alpha=current['purpose'] in ('CHARACTER','CHARACTER_VARIANT'),expected_size=(current['width'],current['height']))
                with self.store.repository.transaction() as con:
                    final=self._current_asset(con,asset_id)
                    final_scope=dict(self.store.repository.scope(con,final['owner_scope'],epoch=final['owner_epoch']))
                    if any(final[key]!=current[key] for key in identity) or final_scope!=scope:raise RepositoryError('RESTORE_FENCE_CHANGED')
                    if output:con.execute('UPDATE media_assets SET file_path=? WHERE asset_id=?',(output['file_path'],asset_id))
                    self.files.event(con,'STAGED_ASSET_REATTACHED',actor,{'asset_id':asset_id,'version':current['version'],'cache_already_present':present})
            return {'asset_id':asset_id,'status':'CURRENT_POLICY_PRESERVED','cache_already_present':present,'visibility':current['visibility'],'quality_status':current['quality_status']}
        except (RepositoryError,OSError,ValueError,sqlite3.Error) as error:
            self._event('STAGED_ACTIVATION_DENIED',actor,{'asset_id':asset_id,'code':getattr(error,'code',type(error).__name__)})
            raise

    def rebuild_manifest_index(self,quarantine_id:str,actor:str):
        """Rebuild a lost head using an existing trusted attempt and remote confirmations."""
        if self.transport is None:raise RepositoryError('RECOVERY_STORAGE_NOT_CONFIGURED',503)
        with self.store.repository.connection() as con:
            row=con.execute('SELECT * FROM recovery_quarantine WHERE quarantine_id=?',(quarantine_id,)).fetchone()
            if not row:raise RepositoryError('QUARANTINE_NOT_FOUND',404)
            manifest=json.loads(row['manifest_json']);asset=self._current_asset(con,manifest.get('asset_id'))
            if any(manifest.get(key)!=value for key,value in {'owner_scope':asset['owner_scope'],'owner_epoch':asset['owner_epoch'],'asset_version':asset['version'],'sha256':asset['sha256'],'bytes':asset['bytes']}.items()):raise RepositoryError('RECOVERY_ASSET_IDENTITY_CHANGED')
            attempt=con.execute("SELECT * FROM upload_attempts WHERE attempt_id=? AND writer_finished=1 AND phase='SYNCED'",(manifest.get('attempt_id'),)).fetchone()
            if not attempt or attempt['asset_id']!=asset['asset_id'] or attempt['asset_version']!=asset['version'] or attempt['manifest_json']!=canonical(manifest):raise RepositoryError('TRUSTED_MANIFEST_LEDGER_REQUIRED')
            attempt=dict(attempt)
        self.transport.check_private()
        raw=self.transport.read(attempt['manifest_key'],attempt['manifest_sha'],version=attempt['manifest_version'],limit=1024*1024)
        if raw.decode('utf-8')!=attempt['manifest_json']:raise RepositoryError('RESTORE_MANIFEST_MISMATCH')
        self.transport.confirm(attempt['image_key'],asset['sha256'],asset['bytes'],attempt['image_version'])
        with self.store.repository.transaction() as con:
            final=self._current_asset(con,asset['asset_id'])
            if any(final[key]!=asset[key] for key in ('version','owner_scope','owner_epoch','sha256')):raise RepositoryError('RESTORE_FENCE_CHANGED')
            con.execute('INSERT INTO remote_heads VALUES(?,?,?,?) ON CONFLICT(asset_id) DO UPDATE SET asset_version=excluded.asset_version,attempt_id=excluded.attempt_id,synced_at=excluded.synced_at',
                (asset['asset_id'],asset['version'],attempt['attempt_id'],time.time()))
            self.files.event(con,'MANIFEST_INDEX_REBUILT',actor,{'quarantine_id':quarantine_id,'asset_id':asset['asset_id'],'version':asset['version']})
        return {'asset_id':asset['asset_id'],'status':'REMOTE_HEAD_REBUILT'}
