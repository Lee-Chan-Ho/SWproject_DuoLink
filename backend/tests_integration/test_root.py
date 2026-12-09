import json
from pathlib import Path
import sqlite3
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from starlette.routing import Mount

from app.main import create_app, GAME_STATE, MEDIA_STATE
from app.game_bootstrap import create_app as game_factory
from app.media_bootstrap import create_app as media_factory
from app.image_manager.workflow_registry import WorkflowError
from validation_support import (settings, verifier, snapshot, compose_body, seed_asset, DeterministicProvider,
                                INTERNAL, REVIEW, OWNER, OTHER, ADMIN)


def root(directory, *, auth=True, mode='director'):
    return create_app(directory/'game.sqlite3', story_mode=mode, provider=DeterministicProvider(),
                      media_settings=settings(directory), session_verifier=verifier() if auth else None)


def operations(app):
    return {(method.upper(),path) for path,values in app.openapi()['paths'].items() for method in values}


def register_and_commit(client):
    for scope,principal in [('scope_a','principal_a'),('scope_b','principal_b')]:
        assert client.post('/api/internal/media/scopes', headers=INTERNAL,
                           json=dict(scope_id=scope,kind='SESSION',principal_id=principal)).status_code == 201
    response = client.post('/api/internal/media/compose', headers=INTERNAL, json=compose_body(snapshot()))
    assert response.status_code == 201, response.text
    data = response.json()
    body = {**{k:snapshot()['scene'][k] for k in ('session_id','state_version','scene_id','scene_revision')},
            'commit_event_id':'poc_event', 'context_id':'poc_context', 'candidate_id':data['prepared']['candidate_id'],
            'payload_hash':data['prepared']['payload_hash'], 'owner_scope':'scope_a', 'owner_epoch':1,
            'generation_intents':data['request']['generation_intents']}
    first = client.post('/api/internal/media/commits', headers=INTERNAL, json=body)
    assert first.status_code == 200 and first.json()['status'] == 'APPLIED'
    assert client.post('/api/internal/media/commits', headers=INTERNAL, json=body).json() == first.json()
    return client.get('/api/internal/media/contexts/poc_context/head',headers=INTERNAL).json()


def test_single_root_real_routes_openapi_and_state(tmp_path):
    app = root(tmp_path)
    a,b = operations(media_factory(settings(tmp_path))),operations(game_factory(tmp_path/'unused.sqlite3'))
    baseline={tuple(item) for item in json.loads((Path(__file__).resolve().parents[1]/'tests_support/api_baseline.json').read_text())}
    voice={item for item in a if item[1].startswith('/api/voice/')}
    account_routes = {('GET', '/api/auth/signup/policy'), ('POST', '/api/auth/signup'),
                      ('GET', '/api/auth/updates'), ('DELETE', '/api/auth/updates')}
    assert len(voice)==8 and len(b)==5 and not a&b and operations(app)==a|b
    assert (a-voice)|b==baseline|account_routes
    assert not any(isinstance(r,Mount) for r in app.routes)
    assert sum(getattr(r,'path',None)=='/docs' for r in app.routes)==1
    with TestClient(app) as client:
        assert client.get('/api/health').status_code==200 and client.get('/health').status_code==200
        assert app.state.ready and all(hasattr(app.state,k) for k in GAME_STATE+MEDIA_STATE if k not in {'uploads','voice'})
        assert app.state.game_store.path != app.state.repository.path
        assert app.state.composer.registry.model_lock_sha256
        assert client.get('/openapi.json').json()['paths'].keys()==app.openapi()['paths'].keys()
    assert not app.state.ready and not any(hasattr(app.state,k) for k in GAME_STATE+MEDIA_STATE)
    assert app.state.lifecycle_events==['game:starting','game:ready','media:starting','media:ready','media:exited','game:exited','root:closed']


def test_database_separation_and_handles_released(tmp_path):
    with TestClient(root(tmp_path)) as client:
        client.post('/api/sessions',json={'world_id':'director_demo'})
        register_and_commit(client)
    sets=[]
    for name in ['game.sqlite3','media.sqlite3']:
        with sqlite3.connect(tmp_path/name) as con:
            sets.append({r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")})
            con.execute('BEGIN EXCLUSIVE');con.rollback()
            if name=='media.sqlite3':assert con.execute('PRAGMA journal_mode').fetchone()[0]=='delete'
    assert 'game_sessions' in sets[0] and 'scopes' not in sets[0]
    assert 'scopes' in sets[1] and 'game_sessions' not in sets[1]


def test_media_initialization_failure_unwinds_game_and_clears_state(tmp_path,monkeypatch):
    def fail(): raise WorkflowError('REGISTRY_HASH_MISMATCH')
    monkeypatch.setattr('app.media_bootstrap.WorkflowRegistry',fail)
    app=root(tmp_path)
    with pytest.raises(WorkflowError,match='REGISTRY_HASH_MISMATCH'):
        with TestClient(app): pass
    assert app.state.lifecycle_events==['game:starting','game:ready','media:starting','media:exited','game:exited','root:closed']
    assert not app.state.ready and not any(hasattr(app.state,k) for k in GAME_STATE+MEDIA_STATE)
    for path in [tmp_path/'game.sqlite3',tmp_path/'media.sqlite3']:
        with sqlite3.connect(path) as con:con.execute('BEGIN EXCLUSIVE');con.rollback()


def test_media_bootstrap_partial_failure_closes_owned_transports(tmp_path,monkeypatch):
    closed=[]
    class Bridge:
        def __init__(self,*args):pass
        async def close(self):closed.append('bridge')
    class Storage:
        def __init__(self,*args):pass
        def close(self):closed.append('storage')
    def fail(*a,**k):raise RuntimeError('injected upload startup failure')
    monkeypatch.setattr('app.media_bootstrap.OllamaBridge',Bridge)
    monkeypatch.setattr('app.media_bootstrap.create_router',lambda bridge: __import__('fastapi').APIRouter())
    monkeypatch.setattr('app.media_bootstrap.S3Storage',Storage)
    monkeypatch.setattr('app.media_bootstrap.UploadStore',fail)
    s=replace(settings(tmp_path),dev_ollama=True,storage_config=__import__('types').SimpleNamespace(prefix='offline-test'))
    with pytest.raises(RuntimeError,match='injected upload'):
        with TestClient(media_factory(s)):pass
    assert closed==['storage','bridge']


def test_rejects_shared_database_path(tmp_path):
    with pytest.raises(ValueError,match='separate'):
        create_app(tmp_path/'media.sqlite3',media_settings=settings(tmp_path))


def test_default_browser_auth_fails_closed(tmp_path):
    with TestClient(root(tmp_path,auth=False)) as client:
        response=client.get('/api/auth/session',headers={'Authorization':'Bearer forged','X-Role':'ADMIN'})
        assert response.status_code==503 and response.json()['code']=='SESSION_AUTH_NOT_CONFIGURED'
        assert response.headers['cache-control']=='private, no-store'
        assert {'cookie','authorization'} <= {v.strip().lower() for v in response.headers['vary'].split(',')}


@pytest.mark.parametrize('headers,code,status', [({},'UNAUTHORIZED',401),
    ({'Authorization':'Bearer wrong'},'UNAUTHORIZED',401),
    ({**INTERNAL,'Origin':'http://localhost:5173'},'INTERNAL_BROWSER_REQUEST_FORBIDDEN',403)])
def test_internal_auth_boundary(tmp_path,headers,code,status):
    with TestClient(root(tmp_path)) as client:
        r=client.post('/api/internal/media/scopes',json={'scope_id':'scope_a','kind':'SESSION','principal_id':'principal_a'},headers=headers)
        assert r.status_code==status and r.json()['code']==code and 'detail' not in r.json()


@pytest.mark.parametrize('route,headers,body,code', [('/api/sessions',{}, {'world_id':19},'VALIDATION_ERROR'),
    ('/api/internal/media/scopes',INTERNAL,{'unexpected':'RAW_PRIVATE_INPUT'},'INVALID_REQUEST')])
def test_validation_formats_do_not_cross_modules(tmp_path,route,headers,body,code):
    with TestClient(root(tmp_path)) as client:
        r=client.post(route,headers=headers,json=body)
        assert r.status_code==422 and 'RAW_PRIVATE_INPUT' not in r.text
        if code=='VALIDATION_ERROR':assert r.json()['detail']['code']==code and 'code' not in r.json()
        else:assert r.json()['code']==code and 'detail' not in r.json()


@pytest.mark.parametrize('path,origin,allowed', [('/api/sessions','http://localhost:5173',True),
    ('/api/sessions','https://untrusted.invalid',False),('/api/auth/session','http://localhost:5173',False),
    ('/api/internal/media/scopes','http://localhost:5173',False)])
def test_cors_preserves_role_boundaries(tmp_path,path,origin,allowed):
    with TestClient(root(tmp_path)) as client:
        r=client.options(path,headers={'Origin':origin,'Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'authorization,content-type'})
        assert (r.headers.get('access-control-allow-origin')==origin)==allowed
        assert r.headers.get('access-control-allow-credentials') is None


def test_director_free_chat_replay_conflicts_and_log(tmp_path):
    app=root(tmp_path)
    with TestClient(app) as client:
        game=client.post('/api/sessions',json={'world_id':'director_demo'}).json()
        path='/api/sessions/'+game['state']['session_id'];auth={'Authorization':'Bearer '+game['session_token']}
        assert client.get(path).json()['detail']['code']=='AUTH_REQUIRED'
        assert client.get(path,headers=OWNER).json()['detail']['code']=='SESSION_NOT_FOUND'
        body={'request_id':'free_chat_1','expected_state_version':0,'message':'\uc548\ub155\ud558\uc138\uc694.'}
        turn=client.post(path+'/turns',headers=auth,json=body)
        assert turn.status_code==200 and turn.json()['state_version']==1 and turn.headers['cache-control']=='no-store'
        assert [m['speaker'] for m in turn.json()['messages']]==['PLAYER','CHARACTER']
        assert client.post(path+'/turns',headers=auth,json=body).json()==turn.json()
        assert client.post(path+'/turns',headers=auth,json={**body,'message':'changed'}).json()['detail']['code']=='REQUEST_CONFLICT'
        assert client.post(path+'/turns',headers=auth,json={**body,'request_id':'stale'}).json()['detail']['code']=='STATE_CONFLICT'
        after=client.get(path,headers=auth).json()
        assert after['scene']['location_id']==game['state']['scene']['location_id']
        assert after['relationships']==game['state']['relationships'] and after['story']['ending_id'] is None
        assert app.state.story_processor.provider.calls>=1
        page=client.get(path+'/messages?limit=1',headers=auth).json()
        older=client.get(path+'/messages',headers=auth,params={'limit':1,'before_id':page['next_before_id']}).json()
        assert len(page['messages'])==len(older['messages'])==1
        assert older['messages'][0]['message_id']<page['messages'][0]['message_id']


def test_private_assets_and_admin_review_authorization(tmp_path):
    review=seed_asset(tmp_path)
    with TestClient(root(tmp_path)) as client:
        assert client.post('/api/internal/media/reviews',headers=REVIEW,json=review).json()['quality_status']=='ACCEPTED'
        path='/api/assets/'+review['asset_id']
        assert client.get(path,headers=OWNER).status_code==200
        assert client.get(path+'/content',headers=OWNER).content.startswith(b'\x89PNG')
        assert client.get(path,headers=OTHER).status_code==404
        assert client.get('/api/admin/media/assets',headers={**OWNER,'X-Role':'ADMIN'}).json()['code']=='CAPABILITY_REQUIRED'
        assert client.get('/api/admin/media/assets',headers=ADMIN).status_code==200
        assert client.get('/api/media-review/pending',headers=OWNER).status_code==403
        assert client.get('/api/media-review/pending',headers=ADMIN).status_code==200
        assert client.post('/api/media-review/decisions',headers=ADMIN,json=review).json()['code']=='REVIEW_ORIGIN_FORBIDDEN'
        assert client.get('/api/auth/session',headers=OWNER).json()['uid']=='principal_a'

    without_generation = create_app(tmp_path/'game.sqlite3', media_settings=replace(settings(tmp_path), generation_enabled=False),
                                    session_verifier=verifier())
    with TestClient(without_generation) as client:
        assert not hasattr(without_generation.state, 'composer')
        assert client.get('/api/assets', headers=OWNER).json()['assets'][0]['asset_id'] == review['asset_id']
        assert client.get('/api/assets', headers=OTHER).json()['assets'] == []
        assert client.get(path+'/content', headers=OWNER).content.startswith(b'\x89PNG')
        assert client.get(path+'/content', headers=OTHER).status_code == 404
        assert client.get('/api/admin/media/assets', headers=OWNER).status_code == 403
        assert client.get('/api/admin/media/assets', headers=ADMIN).status_code == 200
        admin_original = '/api/admin/media/assets/' + review['asset_id'] + '/content'
        assert client.get(admin_original, headers=ADMIN).content.startswith(b'\x89PNG')
        assert client.get('/api/admin/media/audit', headers=ADMIN).status_code == 200
        assert client.get('/api/media-review/pending', headers=ADMIN).status_code == 200
        assert client.post('/api/internal/media/compose', headers=INTERNAL, json=compose_body(snapshot())).json()['code'] == 'GENERATION_NOT_ENABLED'


def test_restart_restores_game_and_media_without_cross_database_writes(tmp_path):
    with TestClient(root(tmp_path,mode='mock')) as client:
        game=client.post('/api/sessions',json={'world_id':'director_demo'}).json()
        auth={'Authorization':'Bearer '+game['session_token']};path='/api/sessions/'+game['state']['session_id']
        turn=client.post(path+'/turns',headers=auth,json={'request_id':'persist','expected_state_version':0,'message':'hello'}).json()
        head=register_and_commit(client)
    with TestClient(root(tmp_path,mode='mock')) as client:
        assert client.get(path,headers=auth).json()['state_version']==turn['state_version']==1
        assert client.get(path+'/messages',headers=auth).json()['messages']==turn['messages']
        assert client.get('/api/internal/media/contexts/poc_context/head',headers=INTERNAL).json()==head
