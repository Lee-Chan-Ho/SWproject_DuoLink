from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'backend'))
sys.path.insert(0, str(ROOT/'backend/tests_support'))
"""A single Uvicorn process; shutdown is controlled by an external stop file."""
import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

import uvicorn
import logging
from validation_support import settings, verifier, DeterministicProvider

args=argparse.ArgumentParser()
args.add_argument('--runtime',type=Path,required=True)
args.add_argument('--port',type=int,required=True)
args.add_argument('--record',type=Path,required=True)
args.add_argument('--stop',type=Path,required=True)
args.add_argument('--application',choices=['factory','product'],default='factory')
args.add_argument('--auth',choices=['closed','synthetic'],default='closed')
args.add_argument('--story',choices=['deterministic','mock','ollama'],default='deterministic')
options=args.parse_args()


async def main():
    if options.story == 'ollama':
        handler=logging.FileHandler(options.record.with_suffix('.director.log'),encoding='utf-8')
        for name in ['app.services.director_turn','app.services.game_director']:
            logger=logging.getLogger(name);logger.setLevel(logging.DEBUG);logger.addHandler(handler)
    s=settings(options.runtime)
    mode='mock' if options.story=='mock' else 'director'
    provider=DeterministicProvider() if options.story=='deterministic' else None
    # Keep each role's real variable names and explicit isolated database settings.
    os.environ.update(DUOLINK_DB_PATH=str(options.runtime/'game.sqlite3'),
        DUOLINK_DATABASE_PATH=str(s.database_path),DUOLINK_STORY_MODE=mode,
        DUOLINK_OLLAMA_MODEL='qwen3.5:9b',DUOLINK_DEV_OLLAMA='0',DUOLINK_GENERATION='1',
        DUOLINK_ASSET_DIRECTORY=str(s.asset_directory),DUOLINK_SQLITE_JOURNAL='DELETE')
    if options.application == 'product':
        os.environ.update(DUOLINK_STORY_MODE='mock', DUOLINK_GENERATION='0')
        sys.path.insert(0, str(ROOT/'tools'))
        from serve_api import build_server
        server=build_server('127.0.0.1', options.port)
        app=None
    else:
        from app.main import create_app
        app=create_app(os.environ['DUOLINK_DB_PATH'],story_mode=mode,provider=provider,
                       media_settings=s,session_verifier=verifier() if options.auth=='synthetic' else None)
        server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=options.port,workers=1,
                                            lifespan='on',access_log=False,log_level='info'))
    task=asyncio.create_task(server.serve())
    startup=None
    while not task.done():
        if server.started and startup is None:
            if app is None:
                from app.main import app
            processor=app.state.story_processor
            startup={'executable':sys.executable,'prefix':sys.prefix,'base_executable':sys._base_executable,'pid':os.getpid(),'port':options.port,'ready':app.state.ready,
                     'processor':type(processor).__name__,'generation_queue':type(getattr(app.state,'generation_queue',None)).__name__,
                     'composer':type(getattr(app.state,'composer',None)).__name__,'assets':type(getattr(app.state,'assets',None)).__name__,
                     'registry':type(getattr(getattr(app.state,'composer',None),'registry',None)).__name__,
                     'game_db':str(app.state.game_store.path),'media_db':str(app.state.repository.path),
                     'provider_type':type(getattr(processor,'provider',None)).__name__,'game_module':type(processor).__module__,'story':options.story,'auth':options.auth,'application':options.application}
            options.record.with_suffix('.startup.json').write_text(json.dumps(startup,indent=2),encoding='utf-8')
        if options.stop.exists():server.should_exit=True
        await asyncio.sleep(0.1)
    await task
    from app.main import GAME_STATE, MEDIA_STATE
    result={'pid':os.getpid(),'port':options.port,'started':startup is not None,
            'events':getattr(app.state,'lifecycle_events',[]),'ready_after_stop':getattr(app.state,'ready',False),
            'owned_state_cleared':not any(hasattr(app.state,k) for k in GAME_STATE+MEDIA_STATE),
            'provider_calls':getattr(getattr(locals().get('processor'),'provider',None),'calls',None)}
    options.record.write_text(json.dumps(result,indent=2),encoding='utf-8')


asyncio.run(main())