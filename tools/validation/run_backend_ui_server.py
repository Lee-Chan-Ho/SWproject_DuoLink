"""Explicit validation server; never imported by the product entry point.
Uses archived proposals as model outputs, with the real Resolver/Director/store.
No forced scores, ending writes, authentication bypass or external media services.
"""
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'backend'))
import argparse
import asyncio
import json
import os
import uvicorn
from app.main import create_app
from app.media_bootstrap import Settings
from app.services.ollama_provider import StoryAIUnavailable

class RecordedProposalProvider:
    context = 4096
    def __init__(self, ending):
        fixture=json.loads((ROOT/'backend/tests_game/fixtures/stage82_live_failure.json').read_text(encoding='utf-8'))
        self.recorded={row['player']:row['proposal'] for row in fixture['routes'][ending] if row['proposal'] is not None}
        self.calls=0
    def generate(self, messages, response_model):
        self.calls+=1
        text=json.loads(messages[1]['content'])['latest_player_message']
        if text=='[validation:ai-unavailable]':raise StoryAIUnavailable('synthetic provider failure')
        data=self.recorded.get(text)
        if data is None:
            # Ordinary unsupported movement must be rejected by the actual Director.
            data=dict(player_intent='CHAT',character_reaction='NONE',emotion='neutral',
                      reply='안녕하세요. 오늘은 어떤 이야기를 나눌까요?',action={'type':'MOVE','target_id':'location_02'},event_outcome=None)
        return response_model.model_validate(data | {'reply':'아, 그렇군요.'})

async def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--runtime',type=Path,required=True);p.add_argument('--port',type=int,required=True)
    p.add_argument('--stop',type=Path,required=True);p.add_argument('--record',type=Path,required=True)
    p.add_argument('--ending',choices=['NORMAL','BAD','HAPPY'],default='NORMAL')
    p.add_argument('--ollama',action='store_true')
    a=p.parse_args();a.runtime.mkdir(parents=True,exist_ok=True)
    # Explicit local paths; no env-file loading and no real Firebase/S3/Comfy configuration.
    os.environ.update(DUOLINK_DB_PATH=str(a.runtime/'game.sqlite3'),DUOLINK_STORY_MODE='director',
                      DUOLINK_OLLAMA_MODEL='qwen3.5:9b',DUOLINK_DEV_OLLAMA='0',DUOLINK_GENERATION='0')
    provider=None if a.ollama else RecordedProposalProvider(a.ending)
    app=create_app(a.runtime/'game.sqlite3',story_mode='director',provider=provider,
                   media_settings=Settings(a.runtime/'media.sqlite3',asset_directory=a.runtime/'assets'))
    server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=a.port,workers=1,access_log=False,log_level='warning'))
    task=asyncio.create_task(server.serve());started=False
    while not task.done():
        if server.started and not started:
            started=True;processor=app.state.story_processor
            a.record.with_suffix('.startup.json').write_text(json.dumps(dict(pid=os.getpid(),executable=sys.executable,prefix=sys.prefix,
                processor=type(processor).__name__,provider=type(processor.provider).__name__,module=type(processor).__module__,
                source=str(sys.modules[type(processor).__module__].__file__),game_db=str(app.state.game_store.path),
                media_db=str(app.state.repository.path),generation=False,firebase=False,s3=False,dev_bridge=False)),encoding='utf-8')
        if a.stop.exists():server.should_exit=True
        await asyncio.sleep(.1)
    await task
    a.record.write_text(json.dumps(dict(started=started,provider_calls=getattr(provider,'calls',None),events=app.state.lifecycle_events,
        ready_after_stop=app.state.ready)),encoding='utf-8')
if __name__=='__main__':asyncio.run(main())
