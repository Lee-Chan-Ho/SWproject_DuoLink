"""Loopback-only operator client. Review secret comes from the process environment, never frontend code."""
import argparse
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
import httpx


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['list','download','decide'])
    parser.add_argument('--base-url',default='http://127.0.0.1:8000')
    parser.add_argument('--asset-id'); parser.add_argument('--output',type=Path); parser.add_argument('--body-file',type=Path)
    args=parser.parse_args(); target=urlsplit(args.base_url)
    if target.scheme!='http' or target.hostname not in ('127.0.0.1','localhost','::1') or target.username or target.password or target.path not in ('','/') or target.query or target.fragment:
        parser.error('Use a loopback HTTP origin')
    token=os.getenv('DUOLINK_REVIEW_TOKEN')
    if not token: parser.error('Set DUOLINK_REVIEW_TOKEN locally before using the operator client')
    with httpx.Client(base_url=args.base_url,headers={'Authorization':'Bearer '+token},timeout=30,follow_redirects=False,trust_env=False) as client:
        if args.action=='list':
            response=client.get('/api/internal/media/reviews/pending'); response.raise_for_status()
            print(json.dumps(response.json(),ensure_ascii=False,indent=2))
        elif args.action=='download':
            from app.media_api.schemas import Identifier
            from pydantic import TypeAdapter
            if not args.asset_id or not args.output: parser.error('download requires --asset-id and --output')
            asset_id=TypeAdapter(Identifier).validate_python(args.asset_id)
            response=client.get('/api/internal/media/reviews/assets/'+asset_id+'/content'); response.raise_for_status()
            args.output.parent.mkdir(parents=True,exist_ok=True)
            with args.output.open('xb') as stream: stream.write(response.content)
            print(json.dumps({'saved':str(args.output.resolve())},ensure_ascii=False))
        else:
            from app.media_api.reviews import ReviewDecision
            if not args.body_file: parser.error('decide requires --body-file')
            decision=ReviewDecision.model_validate_json(args.body_file.read_text(encoding='utf-8-sig'))
            response=client.post('/api/internal/media/reviews',json=decision.model_dump()); response.raise_for_status()
            print(json.dumps(response.json(),ensure_ascii=False,indent=2))


if __name__=='__main__': main()
