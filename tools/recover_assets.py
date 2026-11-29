"""Explicit local maintenance. Scans do not move files; no recursive deletion or GPU work."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from app.image_manager.repository import MediaRepository,RepositoryError
from app.image_manager.compose import AssetStore
from app.image_manager.recovery import RecoveryService
from app.image_manager.storage import StorageConfig,S3Storage,StorageError
from app.workers.upload import UploadStore


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',type=Path,required=True);parser.add_argument('--assets',type=Path,required=True)
    commands=parser.add_subparsers(dest='command',required=True)
    backup=commands.add_parser('backup');backup.add_argument('--output',type=Path,required=True)
    stage=commands.add_parser('stage');stage.add_argument('--backup',type=Path,required=True);stage.add_argument('--output',type=Path,required=True);stage.add_argument('--sha256',required=True)
    scan=commands.add_parser('scan');scan.add_argument('--minimum-age',type=int,default=86400)
    quarantine=commands.add_parser('quarantine');quarantine.add_argument('--scan-id',required=True)
    commands.add_parser('reconcile-files')
    activate=commands.add_parser('activate');activate.add_argument('--stage',type=Path,required=True);activate.add_argument('--source-assets',type=Path,required=True);activate.add_argument('--asset-id',required=True)
    manifest=commands.add_parser('manifest-import');manifest.add_argument('--manifest',type=Path,required=True)
    index=commands.add_parser('manifest-rebuild');index.add_argument('--quarantine-id',required=True)
    events=commands.add_parser('events');events.add_argument('--limit',type=int,default=30)
    args=parser.parse_args()
    if not args.database.is_file():parser.error('Use an existing current authority database')
    if args.command=='events' and not 1<=args.limit<=200:parser.error('Event limit must be 1..200')
    repo=MediaRepository(args.database);assets=AssetStore(repo,args.assets)
    config=StorageConfig.from_environment() if args.command=='manifest-rebuild' else None
    store=UploadStore(repo,assets,prefix=config.prefix if config else 'duolink-private')
    transport=S3Storage(config) if config else None
    recovery=RecoveryService(store,transport);actor='local_recovery_operator'
    try:
        if args.command=='backup':result=recovery.backup(args.output)
        elif args.command=='stage':result=recovery.restore_backup_to_staging(args.backup,args.output,args.sha256)
        elif args.command=='scan':result=recovery.files.scan(actor,minimum_age=args.minimum_age)
        elif args.command=='quarantine':result=recovery.files.quarantine(args.scan_id,actor)
        elif args.command=='reconcile-files':result=recovery.files.reconcile(actor)
        elif args.command=='activate':result=recovery.activate_staged_asset(args.stage,args.source_assets,args.asset_id,actor)
        elif args.command=='manifest-import':
            with args.manifest.open('rb') as stream:raw=stream.read(1024*1024+1)
            result={'quarantine_id':recovery.quarantine_manifest(raw),'state':'QUARANTINED'}
        elif args.command=='manifest-rebuild':result=recovery.rebuild_manifest_index(args.quarantine_id,actor)
        else:
            with repo.connection() as con:result=[dict(row) for row in con.execute('SELECT * FROM recovery_events ORDER BY created_at DESC,rowid DESC LIMIT ?',(args.limit,))]
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except (RepositoryError,StorageError,OSError,ValueError,sqlite3.Error) as error:
        print(json.dumps({'status':'FAILED','code':getattr(error,'code',type(error).__name__)}));return 1
    finally:
        if transport:transport.close()
    return 0


if __name__=='__main__':raise SystemExit(main())
