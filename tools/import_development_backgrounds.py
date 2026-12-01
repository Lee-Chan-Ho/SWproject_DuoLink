"""Import the two existing development backgrounds to one verified owner as review pending.

Default dry run. No new image generation, role changes, Firestore writes or approval.
"""
import argparse
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'backend'))
from firebase_admin import auth
from app.image_manager.repository import MediaRepository,RepositoryError
from app.image_manager.compose import AssetStore
from app.media_api.firebase_gateway import FirebaseGateway
from app.media_api.asset_import import import_background


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--key',type=Path,required=True);parser.add_argument('--uid',required=True)
    parser.add_argument('--project',default='duolink-jun');parser.add_argument('--apply',action='store_true')
    args=parser.parse_args();gateway=None;report={'assets':[],'firestore_writes':0,'gpu_used':False,'auto_approved':False}
    try:
        repository=MediaRepository(ROOT/'.local/firebase/media.sqlite');assets=AssetStore(repository,ROOT/'.local/firebase/assets')
        gateway=FirebaseGateway(args.project,repository,key_path=args.key)
        record=auth.get_user(args.uid,app=gateway.app)
        if record.disabled:raise RepositoryError('ACCOUNT_DISABLED',403)
        binding=gateway._load_binding(args.uid)
        if not binding:raise RepositoryError('ACCOUNT_NOT_ACTIVE',403)
        for filename,location in [('school-courtyard-v1.png','campus_courtyard'),('office-daylight-v1.png','office_open_plan')]:
            rules={'location_id':location,'time_of_day':'afternoon','characters':[],'event_id':None,'ending_id':None}
            result=import_background(repository,assets,binding,(ROOT/'frontend/public/media/backgrounds'/filename).read_bytes(),rules,apply=args.apply)
            report['assets'].append({'source':filename,**result})
        report['status']='APPLIED' if args.apply else 'DRY_RUN'
    except Exception as error:report.update(status='FAILED',code=getattr(error,'code',type(error).__name__))
    finally:
        if gateway:gateway.close()
    target=ROOT/'.local/firebase/background-import.json';target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False));return int(report['status']=='FAILED')


if __name__=='__main__':raise SystemExit(main())
