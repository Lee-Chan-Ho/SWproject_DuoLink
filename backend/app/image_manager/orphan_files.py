"""Only unreferenced immutable outputs can be moved; nothing is deleted."""
import hashlib
import json
import os
from pathlib import Path
import time
from uuid import uuid4
from app.image_manager.file_guard import asset_guard
from app.image_manager.repository import RepositoryError,canonical
from app.image_manager.recovery_schema import SCHEMA


def safe_asset_path(root,relative):
    root=Path(root).resolve();value=Path(relative)
    if value.is_absolute() or '..' in value.parts:raise RepositoryError('RECOVERY_PATH_INVALID')
    path=root/value
    for node in (path,*path.parents):
        if node==root:break
        if node.is_symlink() or node.is_junction():raise RepositoryError('RECOVERY_LINK_REFUSED')
    resolved=path.resolve()
    if not resolved.is_relative_to(root):raise RepositoryError('RECOVERY_PATH_INVALID')
    return resolved


class OrphanFiles:
    def __init__(self,store,*,clock=time.time):
        self.store,self.clock=store,clock
        with store.repository.connection() as con:con.executescript(SCHEMA)

    def event(self,con,kind,actor,payload):
        if not actor or len(actor)>200:raise ValueError('Operator identity required')
        con.execute('INSERT INTO recovery_events VALUES(?,?,?,?,?)',(uuid4().hex,kind,actor,canonical(payload),self.clock()))

    def path(self,relative):
        return safe_asset_path(self.store.assets.directory,relative)

    @staticmethod
    def describe(path):
        before=path.stat();sha=hashlib.sha256()
        with path.open('rb') as stream:
            while block:=stream.read(1024*1024):sha.update(block)
        after=path.stat()
        fields=lambda s:[s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns]
        if fields(before)!=fields(after):raise RepositoryError('RECOVERY_FILE_CHANGED')
        return canonical({'stat':fields(after)}),sha.hexdigest(),after.st_size,after.st_mtime

    @staticmethod
    def protected(con,relative):
        # All registered rows (including blocked/deleted) remain references until
        # their dedicated deletion workflow removes them.
        if con.execute('SELECT 1 FROM media_assets WHERE file_path=?',(relative,)).fetchone():return True
        parts=Path(relative).parts
        if len(parts)<3 or parts[0]!='attempts':return True
        attempt=con.execute('''SELECT a.status,j.status AS job_status FROM generation_attempts a
            JOIN generation_jobs j ON j.job_id=a.job_id WHERE a.attempt_id=?''',(parts[1],)).fetchone()
        terminal=('FAILED','REJECTED','CANCELLED','REVIEW_PENDING','READY')
        return bool(attempt and (attempt['status'] not in terminal or attempt['job_status'] not in terminal))

    def scan(self,actor,*,minimum_age=86400):
        if minimum_age<0:raise ValueError('Invalid grace period')
        scan_id=uuid4().hex;found=[];skipped=0
        with asset_guard(self.store.assets.directory):
            root=self.path('attempts')
            if root.exists():
                for folder,dirs,files in os.walk(root,followlinks=False):
                    dirs[:]=[name for name in dirs if not (Path(folder)/name).is_symlink() and not (Path(folder)/name).is_junction()]
                    for name in files:
                        relative=(Path(folder)/name).relative_to(self.store.assets.directory).as_posix()
                        try:
                            path=self.path(relative)
                            if not path.is_file():continue
                            with self.store.repository.connection() as con:
                                if self.protected(con,relative):continue
                            fingerprint,sha,size,mtime=self.describe(path)
                            if self.clock()-mtime<minimum_age:continue
                            candidate=uuid4().hex
                            found.append({'candidate_id':candidate,'file_path':relative,'fingerprint':fingerprint,'sha256':sha,'bytes':size,
                                'quarantine_path':f'.quarantine/{candidate}/image.png'})
                        except (RepositoryError,OSError):skipped+=1
            with self.store.repository.transaction() as con:
                for item in found:
                    con.execute('INSERT INTO recovery_files VALUES(?,?,?,?,?,?,?,?,?)',(item['candidate_id'],scan_id,item['file_path'],item['fingerprint'],item['sha256'],item['bytes'],item['quarantine_path'],'READY',self.clock()))
                self.event(con,'ORPHAN_SCAN',actor,{'scan_id':scan_id,'candidates':len(found),'skipped':skipped,'minimum_age':minimum_age})
        return {'scan_id':scan_id,'candidates':found,'skipped':skipped,'files_moved':0}

    def quarantine(self,scan_id,actor):
        results=[]
        with asset_guard(self.store.assets.directory):
            with self.store.repository.connection() as con:rows=[dict(row) for row in con.execute('SELECT * FROM recovery_files WHERE scan_id=?',(scan_id,))]
            if not rows:raise RepositoryError('RECOVERY_SCAN_EMPTY_OR_UNKNOWN',404)
            for row in rows:
                if row['status']!='READY':results.append({'candidate_id':row['candidate_id'],'status':row['status']});continue
                source=self.path(row['file_path']);target=self.path(row['quarantine_path'])
                prepared=False
                try:
                    fingerprint,sha,size,_=self.describe(source)
                    if (fingerprint,sha,size)!=(row['fingerprint'],row['sha256'],row['bytes']):raise RepositoryError('RECOVERY_FILE_CHANGED')
                    with self.store.repository.transaction() as con:
                        if self.protected(con,row['file_path']):raise RepositoryError('RECOVERY_FILE_NOW_REFERENCED')
                        con.execute("UPDATE recovery_files SET status='MOVING' WHERE candidate_id=?",(row['candidate_id'],))
                        self.event(con,'ORPHAN_MOVE_PREPARED',actor,{'candidate_id':row['candidate_id']})
                    prepared=True
                    # Only a single file is moved. Both resolved paths stay inside
                    # the explicit asset root and the unique target cannot overwrite.
                    target.parent.mkdir(parents=True,exist_ok=True)
                    self.path(row['quarantine_path']);self.path(row['file_path'])
                    if target.exists():raise RepositoryError('RECOVERY_TARGET_EXISTS')
                    source.rename(target)
                    status='QUARANTINED'
                except RepositoryError as error:status=error.code
                except OSError:status='MOVE_RECONCILIATION_REQUIRED' if prepared else 'RECOVERY_FILE_UNAVAILABLE'
                with self.store.repository.transaction() as con:
                    if status!='MOVE_RECONCILIATION_REQUIRED':con.execute('UPDATE recovery_files SET status=? WHERE candidate_id=?',(status,row['candidate_id']))
                    self.event(con,'ORPHAN_MOVE_RESULT',actor,{'candidate_id':row['candidate_id'],'status':status})
                results.append({'candidate_id':row['candidate_id'],'status':status})
        return results

    def reconcile(self,actor):
        result=[]
        with asset_guard(self.store.assets.directory):
            with self.store.repository.connection() as con:rows=[dict(row) for row in con.execute("SELECT * FROM recovery_files WHERE status='MOVING'")]
            for row in rows:
                source=self.path(row['file_path']);target=self.path(row['quarantine_path']);status='MOVE_RECONCILIATION_REQUIRED'
                if not source.exists() and target.is_file():
                    _,sha,size,_=self.describe(target)
                    if (sha,size)==(row['sha256'],row['bytes']):status='QUARANTINED'
                elif source.is_file() and not target.exists():
                    fingerprint,sha,size,_=self.describe(source)
                    if (fingerprint,sha,size)==(row['fingerprint'],row['sha256'],row['bytes']):status='READY'
                with self.store.repository.transaction() as con:
                    con.execute('UPDATE recovery_files SET status=? WHERE candidate_id=?',(status,row['candidate_id']))
                    self.event(con,'ORPHAN_RECONCILED',actor,{'candidate_id':row['candidate_id'],'status':status})
                result.append({'candidate_id':row['candidate_id'],'status':status})
        return result
