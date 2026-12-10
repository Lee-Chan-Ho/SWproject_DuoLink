"""Import existing experiment PNGs, with evidence, into an explicitly selected runtime.

Dry run by default. Reads Firebase identity/binding; never changes remote documents,
approves assets, starts models, copies a database, or changes running servers.
Manifest: {"assets": [{"file": "...png", "purpose": "CHARACTER", "rules": {...},
"source": {"run_id": "...", "workflow_sha256": "...", "image_sha256": "...",
"model_hashes": {...}, "parameters": {...}}}]}.
External archive sources instead use source_type=EXTERNAL_ARCHIVE,
provider, archive_sha256, archive_member, and image_sha256.
Relative image paths resolve against the manifest directory.
"""
import argparse
import json
from pathlib import Path
from runtime_paths import require_media_database
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from firebase_admin import auth
from app.image_manager.repository import MediaRepository,RepositoryError
from app.image_manager.compose import AssetStore
from app.media_api.firebase_gateway import FirebaseGateway
from app.media_api.asset_import import import_image


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',type=Path,required=True)
    parser.add_argument('--assets',type=Path,required=True)
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--key',type=Path,required=True)
    parser.add_argument('--uid',required=True)
    parser.add_argument('--project',required=True)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    if not args.database.is_file():parser.error('Select an existing runtime database; this command does not provision accounts.')
    manifest=json.loads(args.manifest.read_text(encoding='utf-8-sig'))
    if not isinstance(manifest,dict) or set(manifest)!={'assets'} or not 1<=len(manifest['assets'])<=12:
        parser.error('Manifest must contain 1..12 asset entries')
    args.database=require_media_database(args.database)
    repository=MediaRepository(args.database)
    assets=AssetStore(repository,args.assets)
    gateway=FirebaseGateway(args.project,repository,key_path=args.key)
    try:
        if auth.get_user(args.uid,app=gateway.app).disabled:raise RepositoryError('ACCOUNT_DISABLED',403)
        binding=gateway._load_binding(args.uid)
        if not binding:raise RepositoryError('ACCOUNT_NOT_ACTIVE',403)
        prepared=[]
        for entry in manifest['assets']:
            file=(args.manifest.resolve().parent/entry['file']).resolve()
            if not file.is_file() or file.stat().st_size>32*1024*1024:raise RepositoryError('IMAGE_FILE_LIMIT',422)
            data=file.read_bytes()
            kwargs={name:entry[name] for name in ('purpose','rules','source')}
            if 'style_id' in entry:kwargs['style_id']=entry['style_id']
            # Validate every entry before writing any candidate. No partial writes on
            # malformed later input; a revoked owner still wins at each real write.
            import_image(repository,assets,binding,data,**kwargs)
            prepared.append((data,kwargs))
        results=[import_image(repository,assets,binding,data,**kwargs,apply=args.apply) for data,kwargs in prepared]
        print(json.dumps({'assets':results,'gpu_used':False,'auto_approved':False,'firestore_writes':0},ensure_ascii=False))
    finally:gateway.close()


if __name__=='__main__':main()
