"""Read-only Firebase readiness. Never prints credentials or account details."""
import argparse
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'backend'))
from app.image_manager.repository import MediaRepository
from app.media_api.firebase_gateway import FirebaseGateway


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project',required=True);parser.add_argument('--key',type=Path,required=True)
    parser.add_argument('--output',type=Path,default=ROOT/'.local/firebase/readiness.json');args=parser.parse_args()
    args.output.parent.mkdir(parents=True,exist_ok=True);gateway=None
    try:
        gateway=FirebaseGateway(args.project,MediaRepository(args.output.parent/'media.sqlite'),key_path=args.key)
        report=gateway.readiness()
    except Exception as error:report={'project_id':args.project,'status':'NOT_READY','code':getattr(error,'code',type(error).__name__),'remote_writes':0}
    finally:
        if gateway:gateway.close()
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':main()
