"""Runtime isolation survives env cleanup; product default files stay byte-identical."""
from pathlib import Path
from dataclasses import replace
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.media_bootstrap import Settings
from app.validation_runtime import runtime_environment

ROOT=Path(__file__).resolve().parents[2]

def defaults():
    return [ROOT/'backend/data/duolink.sqlite3',ROOT/'backend/storage/media.sqlite']

def fingerprints(paths=None):
    """Missing default files are protected states, not a reason to skip checks."""
    result={}
    for path in defaults() if paths is None else paths:
        result[str(path)] = ({'exists':True,'bytes':path.stat().st_size,
                              'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
                             if path.exists() else {'exists':False})
    return result

def test_actual_subprocess_inherits_only_isolated_configuration(tmp_path):
    root=tmp_path/'child';parent=dict(os.environ,DUOLINK_DATABASE_PATH=str(defaults()[1]),DUOLINK_INTERNAL_TOKEN='synthetic-must-not-inherit',AWS_SECRET_ACCESS_KEY='synthetic-must-not-inherit')
    env=runtime_environment(root,parent)
    code="""import json,os
from fastapi.testclient import TestClient
from app.main import app
with TestClient(app):
 assert type(app.state.story_processor).__name__=='MockTurnProcessor'
 print(json.dumps({'game':str(app.state.game_store.path),'media':str(app.state.repository.path),'assets':os.environ['DUOLINK_ASSET_DIRECTORY'],'voice':os.environ['DUOLINK_VOICE_DIRECTORY'],'token_absent':'DUOLINK_INTERNAL_TOKEN' not in os.environ,'aws_absent':'AWS_SECRET_ACCESS_KEY' not in os.environ}))
"""
    before=fingerprints();r=subprocess.run([sys.executable,'-c',code],cwd=ROOT/'backend',env=env,capture_output=True,text=True)
    assert r.returncode==0,r.stderr
    data=json.loads(r.stdout)
    assert all(Path(data[k]).is_relative_to(root) for k in ['game','media','assets','voice'])
    assert data['token_absent'] and data['aws_absent'] and before==fingerprints()

@pytest.mark.parametrize('field',['game','media','assets','voice'])
def test_invalid_validation_paths_fail_before_initialization(tmp_path,monkeypatch,field):
    runtime=tmp_path/'private';runtime.mkdir();outside=tmp_path/'outside';monkeypatch.setenv('DUOLINK_VALIDATION_RUNTIME',str(runtime))
    game=runtime/'game.sqlite3';settings=Settings(runtime/'media.sqlite3',asset_directory=runtime/'assets',voice_directory=runtime/'voice')
    if field=='game':game=outside/'game.sqlite3'
    else:settings=replace(settings,**{{'media':'database_path','assets':'asset_directory','voice':'voice_directory'}[field]:outside/field})
    with pytest.raises(ValueError,match='Validation path'):create_app(game,story_mode='mock',media_settings=settings)
    assert not outside.exists()


def test_clearing_environment_cannot_open_product_default_db(tmp_path,monkeypatch):
    before=fingerprints()
    for key in list(os.environ):
        if key.startswith('DUOLINK_'):monkeypatch.delenv(key)
    with pytest.raises(ValueError,match='Validation path'):
        with TestClient(create_app()):pass
    assert fingerprints()==before


def test_direct_sqlite_escape_is_blocked_even_without_marker(monkeypatch):
    before=fingerprints();monkeypatch.delenv('DUOLINK_VALIDATION_RUNTIME',raising=False)
    with pytest.raises(ValueError,match='Validation path'):sqlite3.connect(defaults()[1])
    assert fingerprints()==before


def test_standalone_smoke_has_explicit_closed_media(tmp_path,monkeypatch):
    from app.services.smoke_runtime import create_app as smoke_app
    before=fingerprints();monkeypatch.setenv('DUOLINK_DATABASE_PATH',str(defaults()[1]));monkeypatch.setenv('DUOLINK_FIREBASE_AUTH','1');monkeypatch.setenv('DUOLINK_FIREBASE_PROJECT_ID','synthetic-do-not-use')
    game=tmp_path/'smoke.sqlite3'
    with TestClient(smoke_app(game,story_mode='mock')) as client:
        assert client.app.state.repository.path==game.with_name('smoke-media.sqlite3')
        assert client.app.state.session_verifier is None and not hasattr(client.app.state,'voice')
        assert client.post('/api/sessions',json={'world_id':'director_demo'}).status_code==201
    assert fingerprints()==before


@pytest.mark.parametrize('present',[(),(0,),(0,1)])
def test_fingerprints_preserve_existing_and_missing_states(tmp_path,present):
    paths=[tmp_path/'game.sqlite3',tmp_path/'media.sqlite3']
    for index in present:paths[index].write_bytes(b'synthetic preservation sentinel')
    before=fingerprints(paths)
    for index,path in enumerate(paths):
        if index in present:
            assert before[str(path)]=={'exists':True,'bytes':len(b'synthetic preservation sentinel'),
                                      'sha256':hashlib.sha256(b'synthetic preservation sentinel').hexdigest()}
        else:assert before[str(path)]=={'exists':False} and not path.exists()
    assert fingerprints(paths)==before
