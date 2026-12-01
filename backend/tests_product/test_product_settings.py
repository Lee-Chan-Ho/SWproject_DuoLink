"""Product configuration and launcher tests. All external transports are injected fakes."""
import importlib.util
import os
from dataclasses import replace
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.media_bootstrap import Settings
from app.server_settings import media_settings_from_environment
from app.config import get_ollama_settings
from app.image_manager.storage import StorageConfig
from app.media_api.schemas import RegisterScope
from validation_support import FakeVerifier, grant, OWNER, INTERNAL, settings

ROOT=Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch):
    for key in list(os.environ):
        if key.startswith(('DUOLINK_','AWS_')) or key=='GOOGLE_APPLICATION_CREDENTIALS':monkeypatch.delenv(key,raising=False)
    monkeypatch.setenv('AWS_EC2_METADATA_DISABLED','true')


def application(tmp_path,s=None,verifier=None):
    return create_app(tmp_path/'game.sqlite3',story_mode='mock',media_settings=s or settings(tmp_path),session_verifier=verifier)


def gateway_fake(monkeypatch,events):
    class Gateway:
        def __init__(self,project,repository):
            events.append(('firebase:created',project))
            repository.register_scope(RegisterScope(scope_id='scope_a',kind='SESSION',principal_id='principal_a'))
            self.verifier=FakeVerifier({OWNER['Authorization']:grant()})
        def close(self):events.append('firebase:closed')
    monkeypatch.setattr('app.media_api.firebase_gateway.FirebaseGateway',Gateway)


def storage_fake(monkeypatch,events):
    class Storage:
        def __init__(self,config):events.append(('storage:created',config.bucket))
        def close(self):events.append('storage:closed')
    monkeypatch.setattr('app.media_bootstrap.S3Storage',Storage)


def test_product_defaults_keep_auth_closed_and_external_services_off(tmp_path,monkeypatch):
    def forbidden(*a,**k):raise AssertionError('External client must not be created by default')
    monkeypatch.setattr('app.media_api.firebase_gateway.FirebaseGateway',forbidden)
    monkeypatch.setattr('app.media_bootstrap.S3Storage',forbidden)
    with TestClient(application(tmp_path)) as client:
        assert client.get('/health').status_code==200
        assert client.get('/api/auth/session',headers={'Authorization':'Bearer forged','X-Role':'ADMIN'}).json()['code']=='SESSION_AUTH_NOT_CONFIGURED'
        assert not hasattr(client.app.state,'uploads')


def test_explicit_firebase_uses_existing_gateway_and_closes_it(tmp_path,monkeypatch):
    events=[];gateway_fake(monkeypatch,events)
    s=replace(settings(tmp_path),firebase_project_id='offline-project')
    app=application(tmp_path,s)
    with TestClient(app) as client:
        assert client.get('/api/auth/session',headers=OWNER).json()['uid']=='principal_a'
        assert client.get('/api/auth/session').status_code==401
    assert events==[('firebase:created','offline-project'),'firebase:closed']
    assert not app.state.ready and not hasattr(app.state,'session_verifier')


def test_explicit_s3_initializes_only_with_opt_in_and_closes(tmp_path,monkeypatch):
    events=[];storage_fake(monkeypatch,events)
    s=replace(settings(tmp_path),storage_config=StorageConfig('offline-test-bucket','us-east-1'))
    with TestClient(application(tmp_path,s)) as client:
        assert client.app.state.uploads.repository is client.app.state.repository
        assert client.get('/health').status_code==200
    assert events==[('storage:created','offline-test-bucket'),'storage:closed']


@pytest.mark.parametrize('failure', ['registry','upload'])
def test_configured_transports_close_on_media_startup_failure(tmp_path,monkeypatch,failure):
    events=[];gateway_fake(monkeypatch,events);storage_fake(monkeypatch,events)
    def fail(*a,**k):raise RuntimeError('injected startup failure')
    monkeypatch.setattr('app.media_bootstrap.'+('WorkflowRegistry' if failure=='registry' else 'UploadStore'),fail)
    s=replace(settings(tmp_path),firebase_project_id='offline-project',storage_config=StorageConfig('offline-test-bucket','us-east-1'))
    app=application(tmp_path,s)
    with pytest.raises(RuntimeError,match='injected startup failure'):
        with TestClient(app):pass
    if failure=='registry':assert events==[('firebase:created','offline-project'),'firebase:closed']
    else:assert events==[('firebase:created','offline-project'),('storage:created','offline-test-bucket'),'storage:closed','firebase:closed']
    assert app.state.lifecycle_events[-3:]==['media:exited','game:exited','root:closed']
    assert not hasattr(app.state,'game_store') and not hasattr(app.state,'repository')


def test_explicit_injected_verifier_does_not_construct_sdk(tmp_path,monkeypatch):
    def forbidden(*a,**k):raise AssertionError('Injected verifier must be used')
    monkeypatch.setattr('app.media_api.firebase_gateway.FirebaseGateway',forbidden)
    v=FakeVerifier({})
    with TestClient(application(tmp_path,replace(settings(tmp_path),firebase_project_id='offline-project'),v)) as client:
        assert client.app.state.session_verifier is v
        assert client.get('/api/auth/session').status_code==401


def test_game_firebase_and_internal_tokens_are_not_interchangeable(tmp_path,monkeypatch):
    events=[];gateway_fake(monkeypatch,events)
    with TestClient(application(tmp_path,replace(settings(tmp_path),firebase_project_id='offline-project'))) as client:
        game=client.post('/api/sessions',json={'world_id':'director_demo'}).json()
        token={'Authorization':'Bearer '+game['session_token']}
        assert client.get('/api/auth/session',headers=token).status_code==401
        assert client.get('/api/auth/session',headers=INTERNAL).status_code==401
        assert client.get('/api/sessions/'+game['state']['session_id'],headers=OWNER).status_code==404
        assert client.get('/api/sessions/'+game['state']['session_id'],headers=token).status_code==200


def test_process_settings_use_separate_databases_and_opt_in_generation(tmp_path,monkeypatch):
    monkeypatch.setenv('DUOLINK_DB_PATH',str(tmp_path/'game.sqlite3'))
    monkeypatch.setenv('DUOLINK_DATABASE_PATH',str(tmp_path/'media.sqlite3'))
    monkeypatch.setenv('DUOLINK_GENERATION','1')
    app=create_app()
    with TestClient(app):
        assert app.state.game_store.path.resolve()==(tmp_path/'game.sqlite3').resolve()
        assert app.state.repository.path.resolve()==(tmp_path/'media.sqlite3').resolve()
        assert app.state.composer.registry.model_lock_sha256
        with app.state.repository.connection() as con:assert con.execute('PRAGMA journal_mode').fetchone()[0]=='delete'


def test_dotenv_file_is_not_implicitly_loaded(tmp_path,monkeypatch):
    (tmp_path/'.env').write_text('DUOLINK_STORY_MODE=director\nDUOLINK_GENERATION=1\nDUOLINK_FIREBASE_AUTH=1\n')
    monkeypatch.chdir(tmp_path)
    s=media_settings_from_environment()
    assert s.generation_enabled is False and s.firebase_project_id is None
    with TestClient(create_app(tmp_path/'game.sqlite3',media_settings=Settings(tmp_path/'media.sqlite3'))) as client:
        assert type(client.app.state.story_processor).__name__=='MockTurnProcessor'


def test_game_and_media_models_are_explicitly_separate(monkeypatch):
    monkeypatch.setenv('DUOLINK_OLLAMA_MODEL','qwen3.5:9b')
    assert get_ollama_settings()['model']=='qwen3.5:9b'
    assert media_settings_from_environment().ollama_model=='gemma4:26b'
    monkeypatch.setenv('DUOLINK_MEDIA_OLLAMA_MODEL','media-model-explicit')
    assert media_settings_from_environment().ollama_model=='media-model-explicit'
    assert get_ollama_settings()['model']=='qwen3.5:9b'


def test_explicit_firebase_requires_project_id(monkeypatch):
    monkeypatch.setenv('DUOLINK_FIREBASE_AUTH','1')
    with pytest.raises(ValueError,match='DUOLINK_FIREBASE_PROJECT_ID'):media_settings_from_environment()


def test_explicit_s3_environment_maps_to_existing_config(monkeypatch):
    monkeypatch.setenv('DUOLINK_STORAGE','s3');monkeypatch.setenv('DUOLINK_S3_BUCKET','offline-test-bucket');monkeypatch.setenv('DUOLINK_S3_REGION','us-east-1')
    config=media_settings_from_environment().storage_config
    assert config.bucket=='offline-test-bucket' and config.region=='us-east-1'


def test_hardlinked_database_aliases_are_rejected(tmp_path):
    a=tmp_path/'game.sqlite3';a.write_bytes(b'')
    media=tmp_path/'media.sqlite3';os.link(a,media)
    with pytest.raises(ValueError,match='separate'):
        application(tmp_path,Settings(media))


def test_existing_wal_safety_guard_is_preserved(tmp_path):
    with pytest.raises(RuntimeError,match='WAL requires SQLite'):
        with TestClient(application(tmp_path,replace(settings(tmp_path),journal_mode='WAL'))):pass


@pytest.mark.parametrize('path,method,status', [('/does-not-exist','GET',404),('/api/sessions','DELETE',405),('/api/auth/session','POST',405)])
def test_undefined_routes_and_methods_do_not_gain_access(tmp_path,path,method,status):
    with TestClient(application(tmp_path)) as client:
        r=client.request(method,path,headers={'Authorization':'Bearer forged','X-Role':'ADMIN'})
        assert r.status_code==status
        assert 'access-control-allow-origin' not in r.headers


@pytest.mark.parametrize('script', ['serve_api.py','serve_firebase.py','serve_review.py','serve_review_standalone.py'])
def test_product_and_explicit_legacy_launchers_have_safe_help(script):
    result=subprocess.run([sys.executable,str(ROOT/'tools'/script),'--help'],capture_output=True,text=True)
    assert result.returncode==0 and 'usage:' in result.stdout.lower()


def test_product_launcher_uses_single_real_import_string(monkeypatch):
    sys.path.insert(0,str(ROOT/'tools'))
    import serve_api
    server=serve_api.build_server('127.0.0.1',8123)
    assert server.config.app=='app.main:app' and server.config.workers==1 and server.config.port==8123


def test_production_modules_do_not_import_validation_fakes():
    for path in (ROOT/'backend/app').rglob('*.py'):
        text=path.read_text(encoding='utf-8')
        assert 'from validation_support import' not in text and 'FakeVerifier' not in text and 'DeterministicProvider' not in text