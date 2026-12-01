"""Start a loopback operator console; never start generation/upload workers."""
import argparse
import json
import os
from pathlib import Path
import sys
import webbrowser

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
import uvicorn
from app.image_manager.repository import MediaRepository
from app.image_manager.compose import AssetStore
from app.workers.generation_store import GenerationQueue
from app.media_api.reviews import ReviewService
from app.media_api.review_console import create_review_console


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',type=Path,required=True);parser.add_argument('--assets',type=Path,required=True)
    parser.add_argument('--port',type=int,default=8766);parser.add_argument('--open',action='store_true')
    parser.add_argument('--session-file',type=Path,default=ROOT/'.local/review-console/launch.txt')
    args=parser.parse_args()
    if not 1024<=args.port<=65535:parser.error('Use port 1024..65535')
    if not (ROOT/'frontend/dist/index.html').is_file():parser.error('Build frontend first: npm run build')
    if not args.database.is_file():parser.error('Use an existing media database')
    repo=MediaRepository(args.database);assets=AssetStore(repo,args.assets)
    app,session=create_review_console(ReviewService(repo,assets,GenerationQueue(repo)),ROOT/'frontend/dist',port=args.port)
    url=f'http://127.0.0.1:{args.port}/review#grant={session.grant}'
    # The one-use local grant is never a B/internal/reviewer server secret.
    # Keep it in ignored local storage, never in HTTP access logs or a VITE variable.
    args.session_file.parent.mkdir(parents=True,exist_ok=True)
    args.session_file.write_text(url,encoding='utf-8')
    (args.session_file.parent/'process.json').write_text(json.dumps({'Pid':os.getpid(),'Url':f'http://127.0.0.1:{args.port}/review'}),encoding='utf-8')
    if args.open:
        import threading
        def open_ready():
            import socket,time
            for _ in range(50):
                try:
                    with socket.create_connection(('127.0.0.1',args.port),timeout=.2):pass
                    webbrowser.open(url);return
                except OSError:time.sleep(.1)
        threading.Thread(target=open_ready,daemon=True).start()
    print(f'Local operator console: http://127.0.0.1:{args.port}/review (one-use link in session file)',flush=True)
    uvicorn.run(app,host='127.0.0.1',port=args.port,access_log=False)


if __name__=='__main__':main()
