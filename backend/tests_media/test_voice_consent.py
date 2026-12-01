import asyncio
import base64
import io
import math
import struct
import subprocess
import wave
from dataclasses import replace
import httpx
import pytest
from pydantic import ValidationError
from app.media_bootstrap import Settings,create_app
from app.image_manager.repository import RepositoryError
from app.image_manager.storage_schema import SCHEMA as STORAGE_SCHEMA
from app.media_api.schemas import RegisterScope
from app.voice.audio import normalize_reference
from app.voice.engine import SynthesisOutput
from app.voice.models import RegisterVoice,SynthesizeVoice
from app.voice.repository import VoiceRepository
from app.voice.worker import SynthesisWorker
from test_browser_asset_access import FakeVerifier,grant


def wav(seconds=5,rate=16000,channels=1,silent=False,clipped=False):
    out=io.BytesIO()
    with wave.open(out,'wb') as target:
        target.setnchannels(channels);target.setsampwidth(2);target.setframerate(rate)
        target.writeframes(b''.join(struct.pack('<h',32767 if clipped else 0 if silent else int(5000*math.sin(i*2*math.pi*200/rate)))*channels for i in range(int(seconds*rate))))
    return out.getvalue()


@pytest.fixture
def voice(repository,tmp_path):
    repository.register_scope(RegisterScope(scope_id='voice_scope',kind='USER',principal_id='voice_owner'))
    repository.register_scope(RegisterScope(scope_id='other_scope',kind='USER',principal_id='other'))
    return VoiceRepository(repository,tmp_path/'voices'),grant('voice_owner','voice_scope'),grant('other','other_scope')


def registration(request='register_one',**overrides):
    return RegisterVoice.model_validate({'request_id':request,'sample_id':'local_sample_one','expected_revision':0,'consent_version':'server-voice-v1',
        'server_storage_and_synthesis_consent':True,'audio_base64':base64.b64encode(wav()).decode(),**overrides})


def synthesis(profile,request='synthesis_one',**overrides):
    return SynthesizeVoice.model_validate({'request_id':request,'profile_id':profile['profile_id'],'profile_version':profile['version'],
        'session_id':'session_dev','context_id':'context_dev','message_id':'line_one','text':'한국어 합성 시험입니다.',
        'source':'DEVELOPMENT_CONFIRMED',**overrides})


@pytest.mark.parametrize('change',[{'server_storage_and_synthesis_consent':False},{'consent_version':'local-voice-v1'},{'server_storage_and_synthesis_consent':None},{'server_storage_and_synthesis_consent':1}])
def test_registration_requires_separate_server_consent(change):
    with pytest.raises(ValidationError):registration(**change)


@pytest.mark.parametrize('data,code',[(b'not audio','VOICE_BYTES_LIMIT'),(wav(silent=True),'VOICE_SILENT'),(wav(clipped=True),'VOICE_CLIPPED'),(wav(seconds=1),'VOICE_DURATION_LIMIT')])
def test_reference_rejects_invalid_audio(data,code):
    with pytest.raises(RepositoryError,match=code):normalize_reference(data)


def test_reference_resamples_stereo_pcm_without_model_dependencies():
    result=normalize_reference(wav(rate=48000,channels=2))
    with wave.open(io.BytesIO(result.wav),'rb') as source:
        assert source.getframerate()==24000 and source.getnchannels()==1 and source.getnframes()==120000


def test_profile_idempotency_owner_epoch_and_replacement(voice):
    store,actor,other=voice;body=registration();profile=store.register(actor,body)
    assert store.register(actor,body)==profile
    with pytest.raises(RepositoryError,match='CONFLICT'):store.register(actor,registration(reference_text='다른 내용'))
    with pytest.raises(RepositoryError,match='NOT_FOUND'):store.delete(other,profile['profile_id'],profile['version'])
    with pytest.raises(RepositoryError):store.enqueue(other,synthesis(profile))
    with pytest.raises(RepositoryError):store.current(replace(actor,auth_epoch=1))
    next_profile=store.register(actor,registration('register_two',expected_revision=1))
    assert next_profile['version']==profile['version']+1
    assert len(list(store.directory.rglob('*.wav')))==1
    with pytest.raises(RepositoryError,match='REVOKED'):store.register(actor,body)


class Engine:
    def __init__(self,callback=lambda:None):self.callback=callback;self.calls=0
    def synthesize(self,*args,**kwargs):
        self.calls+=1;self.callback()
        return SynthesisOutput(wav(seconds=0.5),{'model_id':'SYNTHETIC_FIXTURE'})


def test_durable_synthesis_idempotency_result_access_and_delete(voice):
    store,actor,other=voice;profile=store.register(actor,registration());body=synthesis(profile)
    job=store.enqueue(actor,body)
    assert store.enqueue(actor,body)==job
    assert store.enqueue(actor,synthesis(profile,'second_request'))==job
    engine=Engine();worker=SynthesisWorker(store,engine)
    assert worker.run_once()==job['job_id'] and worker.run_once() is None and engine.calls==1
    assert store.job(actor,job['job_id'])['status']=='SUCCEEDED'
    assert store.result(actor,job['job_id']).startswith(b'RIFF')
    with pytest.raises(RepositoryError,match='NOT_FOUND'):store.result(other,job['job_id'])
    assert store.delete(actor,profile['profile_id'],profile['version'])['status']=='DELETED'
    assert not list(store.directory.rglob('*.wav'))
    with pytest.raises(RepositoryError):store.result(actor,job['job_id'])
    with pytest.raises(RepositoryError):store.register(actor,registration())


@pytest.mark.parametrize('action',['cancel','delete','replace','scope_revoke'])
def test_late_worker_output_is_never_registered_after_revocation(voice,action):
    store,actor,_=voice;profile=store.register(actor,registration());job=store.enqueue(actor,synthesis(profile))
    def revoke():
        if action=='cancel':store.cancel(actor,job['job_id'])
        elif action=='delete':store.delete(actor,profile['profile_id'],profile['version'])
        elif action=='replace':store.register(actor,registration('replacement',expected_revision=1))
        else:
            with store.repository.transaction() as con:con.execute("UPDATE scopes SET auth_epoch=1 WHERE scope_id=?",(actor.owner_scope,))
    SynthesisWorker(store,Engine(revoke)).run_once()
    assert not list((store.directory/'results').glob('*.wav'))
    with store.repository.connection() as con:
        assert con.execute('SELECT status FROM voice_jobs WHERE job_id=?',(job['job_id'],)).fetchone()[0]!='SUCCEEDED'


def test_worker_timeout_is_terminal_and_retries_are_bounded(voice):
    store,actor,_=voice;profile=store.register(actor,registration())
    class Timeout:
        def synthesize(self,*args,**kwargs):raise subprocess.TimeoutExpired('fixture',180)
    worker=SynthesisWorker(store,Timeout())
    for index in range(3):
        job=store.enqueue(actor,synthesis(profile,'request_'+str(index)));worker.run_once()
        assert store.job(actor,job['job_id'])['status']=='TIMED_OUT'
    with pytest.raises(RepositoryError,match='RETRY_LIMIT'):store.enqueue(actor,synthesis(profile,'request_four'))


def test_scope_deletion_journal_blocks_profile_registration(voice):
    store,actor,_=voice
    with store.repository.connection() as con:
        con.executescript(STORAGE_SCHEMA)
        con.execute("INSERT INTO storage_deletions VALUES(?,'gone',2,'COMPLETE','audit/gone',0,NULL)",(actor.owner_scope,))
    with pytest.raises(RepositoryError,match='REVOKED'):store.register(actor,registration())
    assert not list(store.directory.rglob('*.wav'))


def test_cancel_before_enqueue_and_stale_registration_after_delete_are_fenced(voice):
    store,actor,_=voice;profile=store.register(actor,registration())
    body=synthesis(profile)
    store.cancel_request(actor,body.request_id)
    with pytest.raises(RepositoryError,match='REQUEST_CANCELLED'):store.enqueue(actor,body)
    stale=registration('late_register',expected_revision=1)
    store.delete(actor,profile['profile_id'],profile['version'])
    assert store.delete(actor,profile['profile_id'],profile['version'])['status']=='DELETED'
    with pytest.raises(RepositoryError,match='REVISION_CONFLICT'):store.register(actor,stale)
    status=store.status(actor);assert status=={'profile':None,'revision':2}
    assert store.register(actor,registration('fresh_register',expected_revision=2))['version']==3


def test_duplicate_request_alias_cancels_the_original_job_and_rejects_mutation(voice):
    store,actor,_=voice;profile=store.register(actor,registration())
    job=store.enqueue(actor,synthesis(profile))
    assert store.enqueue(actor,synthesis(profile,'alias'))==job
    with pytest.raises(RepositoryError,match='CONFLICT'):store.enqueue(actor,synthesis(profile,'alias',text='변경된 대사'))
    store.cancel_request(actor,'alias')
    assert store.job(actor,job['job_id'])['status']=='CANCELLED'


def test_voice_api_auth_consent_private_cache_and_unconfigured_engine(voice):
    store,actor,other=voice
    app=create_app(Settings(store.repository.path,voice_enabled=True,voice_directory=store.directory),
        session_verifier=FakeVerifier({'Bearer owner':actor,'Bearer other':other}))
    async def run():
        async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            headers={'Authorization':'Bearer owner','Origin':'http://test'}
            assert (await client.get('/api/voice/profile')).status_code==401
            response=await client.post('/api/voice/profile',headers=headers,json=registration().model_dump())
            assert response.status_code==201 and response.headers['cache-control']=='private, no-store'
            profile=response.json()
            assert (await client.post('/api/voice/synthesis',headers=headers,json=synthesis(profile).model_dump())).status_code==503
            assert (await client.post('/api/voice/profile',headers={**headers,'Origin':'http://evil'},json=registration().model_dump())).status_code==403
            assert (await client.post('/api/voice/profiles/'+profile['profile_id']+'/delete',headers={**headers,'Authorization':'Bearer other'},json={'expected_version':profile['version']})).status_code==404
            assert (await client.get('/api/voice/profile?owner_scope=other_scope',headers=headers)).status_code==403
    asyncio.run(run())


def test_voice_api_fixture_synthesis_content_cancel_and_delete(voice):
    store,actor,_=voice
    app=create_app(Settings(store.repository.path,voice_enabled=True,voice_engine_configured=True,voice_directory=store.directory),
        session_verifier=FakeVerifier({'Bearer owner':actor}),allow_development_voice=True)
    async def run():
        async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            headers={'Authorization':'Bearer owner','Origin':'http://test'}
            assert (await client.get('/api/voice/profile',headers=headers)).json()['revision']==0
            denied=registration().model_dump();denied['server_storage_and_synthesis_consent']=False
            assert (await client.post('/api/voice/profile',headers=headers,json=denied)).status_code==422
            profile=(await client.post('/api/voice/profile',headers=headers,json=registration().model_dump())).json()
            response=await client.post('/api/voice/synthesis',headers=headers,json=synthesis(profile).model_dump())
            assert response.status_code==202
            job=response.json();SynthesisWorker(app.state.voice,Engine()).run_once()
            assert (await client.get('/api/voice/jobs/'+job['job_id'],headers=headers)).json()['status']=='SUCCEEDED'
            audio=await client.get('/api/voice/jobs/'+job['job_id']+'/content',headers=headers)
            assert audio.status_code==200 and audio.headers['content-type']=='audio/wav' and audio.content.startswith(b'RIFF')
            assert (await client.post('/api/voice/requests/cancel',headers=headers,json={'request_id':'synthesis_one'})).status_code==200
            assert (await client.get('/api/voice/jobs/'+job['job_id']+'/content',headers=headers)).status_code==404
            assert (await client.post('/api/voice/profiles/'+profile['profile_id']+'/delete',headers=headers,json={'expected_version':1})).status_code==200
            assert (await client.get('/api/voice/profile',headers=headers)).json()['profile'] is None
    asyncio.run(run())


def test_voice_feature_stays_closed_by_default(voice):
    store,actor,_=voice
    app=create_app(Settings(store.repository.path),session_verifier=FakeVerifier({'Bearer owner':actor}),allow_development_voice=True)
    async def run():
        async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            assert (await client.get('/api/voice/profile',headers={'Authorization':'Bearer owner'})).status_code==503
    asyncio.run(run())
