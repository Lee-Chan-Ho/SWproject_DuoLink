"""Compatibility launcher for the single product API; explicit local runtime optional.
No worker/model/environment is created. Firebase auth still requires explicit config.
"""
import argparse
import json
import os
from pathlib import Path
from serve_api import build_server


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host',default='127.0.0.1');parser.add_argument('--port',type=int,default=8000)
    parser.add_argument('--runtime-directory',type=Path)
    args=parser.parse_args()
    if not 1<=args.port<=65535:parser.error('Use port 1..65535')
    runtime=args.runtime_directory or (Path(os.environ['DUOLINK_RUNTIME_DIRECTORY']) if os.getenv('DUOLINK_RUNTIME_DIRECTORY') else None)
    if runtime is not None:
        runtime=runtime.expanduser().resolve();runtime.mkdir(parents=True,exist_ok=True)
        os.environ.setdefault('DUOLINK_DB_PATH',str(runtime/'game.sqlite3'))
        os.environ.setdefault('DUOLINK_DATABASE_PATH',str(runtime/'media.sqlite'))
        os.environ.setdefault('DUOLINK_ASSET_DIRECTORY',str(runtime/'assets'))
        os.environ.setdefault('DUOLINK_VOICE_DIRECTORY',str(runtime/'voice'))
        (runtime/'api-process.json').write_text(json.dumps({'Pid':os.getpid(),'Port':args.port}),encoding='utf-8')
    build_server(args.host,args.port).run()

if __name__=='__main__':main()
