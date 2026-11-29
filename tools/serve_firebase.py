"""Run the Firebase-enabled local API only. No GPU worker or bucket client."""
import argparse
import json
import os
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'backend'))
import uvicorn
from app.main import create_app

parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--port',type=int,default=8010);args=parser.parse_args()
folder=Path(os.environ['DUOLINK_RUNTIME_DIRECTORY']) if os.getenv('DUOLINK_RUNTIME_DIRECTORY') else ROOT/'.local/firebase'
folder.mkdir(parents=True,exist_ok=True)
(folder/'api-process.json').write_text(json.dumps({'Pid':os.getpid(),'Port':args.port}),encoding='utf-8')
uvicorn.run(create_app(),host='127.0.0.1',port=args.port,access_log=False)
