"""Root-app voice/import regressions. Synthetic audio/PNG and authenticated fixtures only."""
import asyncio
import json
import hashlib
import importlib.util
import sqlite3
from dataclasses import replace
from pathlib import Path
import sys
import time

import pytest
from fastapi.testclient import TestClient
from app.main import create_app, GAME_STATE, MEDIA_STATE
from app.media_bootstrap import Settings
from app.image_manager.repository import MediaRepository
from app.media_api.schemas import RegisterScope
from validation_support import FakeVerifier, grant
from test_voice_consent import registration, synthesis, Engine
import test_asset_import as imports
from app.voice.worker import SynthesisWorker
from app.voice.body_limit import MAX_VOICE_BODY


def root(tmp_path, *, development=False, enabled=True, configured=True):
    actor=grant('voice_owner','voice_scope')
    actors={'Bearer owner':actor,'Bearer other':grant('other','other_scope'),
            'Bearer expired':replace(actor,expires_at=time.time()-1),
            'Bearer stale':replace(actor,auth_epoch=1)}
    app=create_app(tmp_path/'game.sqlite3',story_mode='mock',
        media_settings=Settings(tmp_path/'media.sqlite3',voice_enabled=enabled,voice_engine_configured=configured,voice_directory=tmp_path/'voice'),
        session_verifier=FakeVerifier(actors),allow_development_voice=development)
    return app


def seed(app):
    app.state.repository.register_scope(RegisterScope(scope_id='voice_scope',kind='USER',principal_id='voice_owner'))
    app.state.repository.register_scope(RegisterScope(scope_id='other_scope',kind='USER',principal_id='other'))


HEADERS={'Authorization':'Bearer owner','Origin':'http://testserver'}


def test_product_voice_synthesis_stays_closed_even_when_engine_flag_true(tmp_path):
    app=root(tmp_path)
    with TestClient(app) as client:
        seed(app)
        profile=client.post('/api/voice/profile',headers=HEADERS,json=registration().model_dump())
        assert profile.status_code==201
        status=client.get('/api/voice/profile',headers=HEADERS)
        assert status.status_code==200 and not status.json()['engine_configured'] and not status.json()['engine_verified']
        response=client.post('/api/voice/synthesis',headers=HEADERS,json=synthesis(profile.json()).model_dump())
        assert response.status_code==503 and response.json()['code']=='VOICE_ENGINE_NOT_CONFIGURED'
        with app.state.repository.connection() as con:assert con.execute('SELECT count(*) FROM voice_jobs').fetchone()[0]==0
    assert not any(hasattr(app.state,key) for key in GAME_STATE+MEDIA_STATE)


def test_root_fixture_voice_synthesis_cancel_delete_and_private_access(tmp_path):
    app=root(tmp_path,development=True)
    with TestClient(app) as client:
        seed(app);body=registration().model_dump()
        denied=client.post('/api/voice/profile',headers=HEADERS,json=body|{'server_storage_and_synthesis_consent':False})
        assert denied.status_code==422
        profile=client.post('/api/voice/profile',headers=HEADERS,json=body).json()
        queued=client.post('/api/voice/synthesis',headers=HEADERS,json=synthesis(profile).model_dump())
        assert queued.status_code==202
        job=queued.json();assert SynthesisWorker(app.state.voice,Engine()).run_once()==job['job_id']
        content='/api/voice/jobs/'+job['job_id']+'/content'
        result=client.get(content,headers=HEADERS)
        assert result.status_code==200 and result.content.startswith(b'RIFF')
        assert result.headers['cache-control']=='private, no-store'
        assert {'cookie','authorization'}<={s.strip().lower() for s in result.headers['vary'].split(',')}
        assert client.get(content,headers={'Authorization':'Bearer other'}).status_code==404
        assert client.post('/api/voice/requests/cancel',headers=HEADERS,json={'request_id':'synthesis_one'}).status_code==200
        assert client.get(content,headers=HEADERS).status_code==404
        route='/api/voice/profiles/'+profile['profile_id']+'/delete'
        assert client.post(route,headers=HEADERS,json={'expected_version':999}).status_code==409
        assert client.post(route,headers=HEADERS,json={'expected_version':profile['version']}).status_code==200
        assert client.get('/api/voice/profile',headers=HEADERS).json()['profile'] is None
        assert not list((tmp_path/'voice').rglob('*.wav'))


@pytest.mark.parametrize('headers,query,expected',[
    ({},'',401),({'X-Role':'ADMIN'},'',401),({'Authorization':'Bearer forged'},'',401),
    ({'Authorization':'Bearer expired'},'',401),({'Authorization':'Bearer stale'},'',401),
    (HEADERS,'?owner_scope=other_scope',403),
])
def test_root_voice_current_auth_and_identity_override_boundaries(tmp_path,headers,query,expected):
    app=root(tmp_path)
    with TestClient(app) as client:
        seed(app);response=client.get('/api/voice/profile'+query,headers=headers)
        assert response.status_code==expected
        assert 'access-control-allow-origin' not in response.headers


def test_root_voice_origin_and_game_error_dispatch_are_separate(tmp_path):
    with TestClient(root(tmp_path)) as client:
        seed(client.app)
        response=client.post('/api/voice/profile',headers=HEADERS|{'Origin':'http://evil'},json=registration().model_dump())
        assert response.status_code==403 and response.json()['code']=='VOICE_ORIGIN_FORBIDDEN'
        voice=client.post('/api/voice/profile',headers=HEADERS,json={'unexpected':'PRIVATE_RAW'})
        assert voice.status_code==422 and voice.json()['code']=='INVALID_REQUEST' and 'detail' not in voice.json() and 'PRIVATE_RAW' not in voice.text
        game=client.post('/api/sessions',json={'unexpected':'PRIVATE_RAW'})
        assert game.status_code==422 and game.json()['detail']['code']=='VALIDATION_ERROR' and 'code' not in game.json() and 'PRIVATE_RAW' not in game.text


@pytest.mark.parametrize('length,body,chunked',[(None,b'{}',False),('bad',b'{}',False),('14010001',b'',False),('1',b'{}',False),('2',b'{}',True),('14010000',b'x'*(MAX_VOICE_BODY+1),False)])
def test_root_voice_rejects_unbounded_or_misdeclared_body_before_parser(tmp_path,length,body,chunked):
    app=root(tmp_path);events=[]
    async def run():
        headers=[] if length is None else [(b'content-length',length.encode())]
        if chunked:headers.append((b'transfer-encoding',b'chunked'))
        scope={'type':'http','asgi':{'version':'3.0'},'http_version':'1.1','scheme':'http','method':'POST','path':'/api/voice/profile','raw_path':b'/api/voice/profile','query_string':b'','headers':headers,'client':('127.0.0.1',1),'server':('testserver',80),'root_path':''}
        async def receive():return {'type':'http.request','body':body,'more_body':False}
        async def send(event):events.append(event)
        await app(scope,receive,send)
    asyncio.run(run())
    start=next(x for x in events if x['type']=='http.response.start')
    assert start['status']==413
    assert dict(start['headers'])[b'cache-control']==b'private, no-store'
    assert json.loads(b''.join(x.get('body',b'') for x in events))['code']=='VOICE_REQUEST_BYTES_LIMIT'


def test_voice_off_does_not_import_engine_libraries_or_create_private_voice_state(tmp_path):
    app=root(tmp_path,enabled=False)
    before=set(sys.modules)
    with TestClient(app) as client:
        seed(app);assert client.get('/api/voice/profile',headers=HEADERS).status_code==503
        assert not hasattr(app.state,'voice')
    assert not (set(sys.modules)-before)&{'torch','qwen_tts'}
    assert not (tmp_path/'voice').exists()


@pytest.mark.parametrize('character',[False,True])
def test_import_review_catalog_owner_and_version_checks_on_root(tmp_path,monkeypatch,character):
    repository=MediaRepository(tmp_path/'media.sqlite3')
    def factory(settings,session_verifier):
        return create_app(tmp_path/'game.sqlite3',story_mode='mock',media_settings=settings,session_verifier=session_verifier)
    monkeypatch.setattr(imports,'create_app',factory)
    imports.test_import_to_review_to_scene_catalog_and_versioned_original(repository,tmp_path,character)


def test_operator_media_db_guard_refuses_game_or_missing_database_without_writes(tmp_path):
    path=Path(__file__).resolve().parents[2]/'tools/runtime_paths.py'
    spec=importlib.util.spec_from_file_location('role_a_runtime_paths',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    missing=tmp_path/'missing.sqlite'
    with pytest.raises(ValueError):module.require_media_database(missing)
    assert not missing.exists()
    game=tmp_path/'game.sqlite'
    with sqlite3.connect(game) as con:con.execute('CREATE TABLE game_sessions (id TEXT)')
    before=hashlib.sha256(game.read_bytes()).hexdigest()
    with pytest.raises(ValueError,match='separate'):module.require_media_database(game)
    assert hashlib.sha256(game.read_bytes()).hexdigest()==before
    media=MediaRepository(tmp_path/'media.sqlite')
    assert module.require_media_database(media.path)==media.path.resolve()
