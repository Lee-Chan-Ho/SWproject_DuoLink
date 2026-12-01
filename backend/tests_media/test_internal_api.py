from fastapi.testclient import TestClient

from app.media_bootstrap import Settings, create_app

HEADERS = {'Authorization': 'Bearer local-test-credential'}


def test_internal_api_is_disabled_without_explicit_server_credential(tmp_path):
    with TestClient(create_app(Settings(tmp_path/'media.sqlite'))) as client:
        assert client.get('/health').status_code == 200
        assert client.post('/api/internal/media/scopes', json={}).status_code == 503


def test_internal_auth_and_validation_do_not_accept_browser_roles(tmp_path):
    with TestClient(create_app(Settings(tmp_path/'media.sqlite', 'local-test-credential'))) as client:
        route = '/api/internal/media/scopes'
        body = dict(scope_id='scope_a',kind='SESSION',principal_id='principal_a')
        assert client.post(route,json=body).status_code == 401
        assert client.post(route,json=body,headers={**HEADERS,'Origin':'http://localhost:5173'}).status_code == 403
        invalid = client.post(route,json={**body,'role':'admin'},headers=HEADERS)
        assert invalid.status_code == 422
        assert 'admin' not in invalid.text and 'principal_a' not in invalid.text


def test_authenticated_internal_prepare_commit_and_replay(tmp_path, prepare_request):
    with TestClient(create_app(Settings(tmp_path/'media.sqlite', 'local-test-credential'))) as client:
        assert client.post('/api/internal/media/scopes',json=dict(scope_id='scope_a',kind='SESSION',principal_id='principal_a'),headers=HEADERS).status_code == 201
        prepared = prepare_request()
        response = client.post('/api/internal/media/candidates',json=prepared.model_dump(),headers=HEADERS)
        assert response.status_code == 201
        body = dict(commit_event_id='event_a',context_id='ctx_a',candidate_id=prepared.candidate_id,
                    payload_hash=response.json()['payload_hash'],owner_scope='scope_a',owner_epoch=1,
                    session_id=prepared.body.session_id,state_version=0,scene_id=prepared.body.scene_id,
                    scene_revision=prepared.body.scene_revision,
                    generation_intents=[v.model_dump() for v in prepared.generation_intents])
        first = client.post('/api/internal/media/commits',json=body,headers=HEADERS)
        assert first.status_code == 200 and first.json()['status'] == 'APPLIED'
        assert client.post('/api/internal/media/commits',json=body,headers=HEADERS).json() == first.json()
        head = client.get('/api/internal/media/contexts/ctx_a/head',headers=HEADERS)
        assert head.status_code == 200 and head.json()['context_id'] == 'ctx_a'
