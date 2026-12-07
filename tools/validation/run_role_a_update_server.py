"""Loopback-only validation factory: synthetic principals/PNG/audio, never real Firebase/models."""
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'backend'));sys.path.insert(0,str(ROOT/'backend/tests_support'))
import argparse,asyncio,json,os,hashlib,io,math,struct,wave
import uvicorn
from app.main import create_app
from app.media_bootstrap import Settings
from app.media_api.schemas import RegisterScope
from app.media_api.firebase_accounts import FirebaseAccountBinding
from app.media_api.asset_import import import_image
from app.voice.engine import SynthesisOutput
from app.voice.worker import SynthesisWorker
from validation_support import FakeVerifier,grant
from PIL import Image


def fixture_wav(seconds=5,rate=24000):
    stream=io.BytesIO()
    with wave.open(stream,'wb') as out:
        out.setnchannels(1);out.setsampwidth(2);out.setframerate(rate)
        out.writeframes(b''.join(struct.pack('<h',int(4000*math.sin(i*2*math.pi*200/rate))) for i in range(int(seconds*rate))))
    return stream.getvalue()

class FixtureEngine:
    def synthesize(self,*args,**kwargs):return SynthesisOutput(fixture_wav(.2),{'fixture':True,'gpu':False})

async def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--runtime',type=Path,required=True);p.add_argument('--port',type=int,required=True);p.add_argument('--record',type=Path,required=True);p.add_argument('--stop',type=Path,required=True);p.add_argument('--voice',choices=['off','product','fixture'],default='off');a=p.parse_args();a.runtime.mkdir(parents=True,exist_ok=True)
    principals={'owner':grant('fixture_owner','fixture_owner_scope'),'other':grant('fixture_other','fixture_other_scope'),
      'reviewer':grant('fixture_reviewer','fixture_reviewer_scope',frozenset({'media:review'})),
      'admin':grant('fixture_admin','fixture_admin_scope',frozenset({'media:admin','media:review'}))}
    verifier=FakeVerifier({'Bearer fixture-'+role:actor for role,actor in principals.items()})
    settings=Settings(a.runtime/'media.sqlite3',generation_enabled=True,asset_directory=a.runtime/'assets',voice_enabled=a.voice!='off',voice_engine_configured=a.voice!='off',voice_directory=a.runtime/'voice')
    app=create_app(a.runtime/'game.sqlite3',story_mode='mock',media_settings=settings,session_verifier=verifier,allow_development_voice=a.voice=='fixture')
    server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=a.port,workers=1,access_log=False,log_level='warning'));task=asyncio.create_task(server.serve());started=False;worker=None;last_work=0
    while not task.done():
        if server.started and not started:
            started=True
            for actor in principals.values():app.state.repository.register_scope(RegisterScope(scope_id=actor.owner_scope,kind='USER',principal_id=actor.principal_id))
            binding=FirebaseAccountBinding(uid='fixture_owner',owner_scope_id='fixture_owner_scope',owner_epoch=1,auth_epoch=0,status='ACTIVE');assets=[]
            for i,color in enumerate([(20,40,80,255),(40,80,120,255),(80,120,160,255)]):
                data=io.BytesIO();Image.new('RGBA',(8,8),color).save(data,format='PNG');data=data.getvalue()
                source=dict(run_id='fixture_'+str(i),workflow_sha256='b'*64,image_sha256=hashlib.sha256(data).hexdigest(),model_hashes={'synthetic':'c'*64},parameters={'fixture':True})
                result=import_image(app.state.repository,app.state.assets,binding,data,dict(location_id='campus_courtyard',time_of_day='afternoon',characters=[],event_id=None,ending_id=None),purpose='BACKGROUND',source=source,apply=True)
                assets.append(result['asset_id'])
            if a.voice=='fixture':worker=SynthesisWorker(app.state.voice,FixtureEngine())
            a.record.with_suffix('.startup.json').write_text(json.dumps(dict(pid=os.getpid(),executable=sys.executable,prefix=sys.prefix,source=str(sys.modules['app.main'].__file__),port=a.port,voice=a.voice,seed_assets=assets,operations=sorted((m.upper(),p) for p,v in app.openapi()['paths'].items() for m in v),game_db=str(app.state.game_store.path),media_db=str(app.state.repository.path),engine='FixtureEngine' if worker else None,firebase=False,gpu=False)),encoding='utf-8')
        if worker and asyncio.get_running_loop().time()-last_work>.8:
            await asyncio.to_thread(worker.run_once);last_work=asyncio.get_running_loop().time()
        if a.stop.exists():server.should_exit=True
        await asyncio.sleep(.05)
    await task
    a.record.write_text(json.dumps(dict(exit='normal',events=app.state.lifecycle_events,voice_state_cleared=not hasattr(app.state,'voice'),ready=False)),encoding='utf-8')
if __name__=='__main__':asyncio.run(main())
