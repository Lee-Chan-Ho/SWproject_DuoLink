"""Connect an existing Auth UID/email to a role. Default dry run; no password input."""
import argparse
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'backend'))
from firebase_admin import auth
from app.image_manager.repository import MediaRepository
from app.media_api.firebase_gateway import FirebaseGateway
from app.media_api.firebase_provision import provision


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project',default='duolink-jun');parser.add_argument('--key',type=Path,required=True)
    identity=parser.add_mutually_exclusive_group(required=True);identity.add_argument('--uid');identity.add_argument('--email')
    parser.add_argument('--role',choices=['USER','REVIEWER','ADMIN'],required=True);parser.add_argument('--apply',action='store_true')
    args=parser.parse_args();gateway=None
    try:
        gateway=FirebaseGateway(args.project,MediaRepository(ROOT/'.local/firebase/media.sqlite'),key_path=args.key)
        uid=args.uid or auth.get_user_by_email(args.email,app=gateway.app).uid
        print(json.dumps(provision(gateway,uid,args.role,apply=args.apply),ensure_ascii=False))
    except Exception as error:print(json.dumps({'status':'FAILED','code':getattr(error,'code',type(error).__name__)}));return 1
    finally:
        if gateway:gateway.close()
    return 0


if __name__=='__main__':raise SystemExit(main())
