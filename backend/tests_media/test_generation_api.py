from fastapi.testclient import TestClient
from app.media_bootstrap import Settings,create_app

AUTH={'Authorization':'Bearer internal-test-only'}


def compose_body(snapshot):
    body={k:v for k,v in snapshot['composition'].items() if k not in ('context_id','composition_id','composition_revision')}
    return {'candidate_id':'candidate_compose','owner_scope':'scope_a','owner_epoch':1,
        'scene':{**snapshot['scene'],'generation_allowed':True},'body':body,
        'generation':[{'element_id':'background','purpose':'BACKGROUND','workflow_id':'zimage-scene','parameters':{'prompt':'A sunlit campus.'}}]}


def test_generation_routes_require_opt_in_internal_auth_and_reject_browser_origins(tmp_path,snapshot):
    settings=Settings(tmp_path/'media.sqlite',internal_token='internal-test-only',generation_enabled=True)
    with TestClient(create_app(settings)) as client:
        body=compose_body(snapshot)
        assert client.post('/api/internal/media/compose',json=body).status_code==401
        assert client.post('/api/internal/media/compose',json=body,headers={**AUTH,'Origin':'http://127.0.0.1:5173'}).status_code==403
    with TestClient(create_app(Settings(tmp_path/'other.sqlite',internal_token='internal-test-only'))) as client:
        assert client.post('/api/internal/media/compose',json=body,headers=AUTH).status_code==503


def test_prepare_commit_enroll_status_and_cancel_are_durable_without_executing_gpu(tmp_path,snapshot):
    settings=Settings(tmp_path/'media.sqlite',internal_token='internal-test-only',generation_enabled=True)
    with TestClient(create_app(settings)) as client:
        assert client.post('/api/internal/media/scopes',headers=AUTH,json={'scope_id':'scope_a','kind':'SESSION','principal_id':'principal_a'}).status_code==201
        prepared=client.post('/api/internal/media/compose',headers=AUTH,json=compose_body(snapshot)); assert prepared.status_code==201
        data=prepared.json(); commit={**{key:snapshot['scene'][key] for key in ('session_id','state_version','scene_id','scene_revision')},
            'commit_event_id':'event_compose','context_id':'ctx_compose','candidate_id':data['prepared']['candidate_id'],
            'payload_hash':data['prepared']['payload_hash'],'owner_scope':'scope_a','owner_epoch':1,'generation_intents':data['request']['generation_intents']}
        first=client.post('/api/internal/media/commits',headers=AUTH,json=commit); assert first.status_code==200
        assert client.post('/api/internal/media/commits',headers=AUTH,json=commit).json()==first.json()
        head=client.get('/api/internal/media/contexts/ctx_compose/head',headers=AUTH).json(); job=head['pending_job_ids'][0]
        status=client.get(f'/api/internal/media/jobs/{job}',headers=AUTH,params={'owner_scope':'scope_a','owner_epoch':1})
        assert status.json()['status']=='QUEUED'; assert 'prompt' not in status.text and 'file_path' not in status.text
        assert client.get(f'/api/internal/media/jobs/{job}',headers=AUTH,params={'owner_scope':'someone','owner_epoch':1}).status_code==404
        cancelled=client.post(f'/api/internal/media/jobs/{job}/cancel',headers=AUTH,json={'owner_scope':'scope_a','owner_epoch':1})
        assert cancelled.json()['status']=='CANCELLED'
    with TestClient(create_app(settings)) as client:
        assert client.get(f'/api/internal/media/jobs/{job}',headers=AUTH,params={'owner_scope':'scope_a','owner_epoch':1}).json()['status']=='CANCELLED'


def test_arbitrary_generation_graph_cannot_cross_compose_boundary(tmp_path,snapshot):
    with TestClient(create_app(Settings(tmp_path/'media.sqlite',internal_token='internal-test-only',generation_enabled=True))) as client:
        client.post('/api/internal/media/scopes',headers=AUTH,json={'scope_id':'scope_a','kind':'SESSION','principal_id':'principal_a'})
        body=compose_body(snapshot); body['generation'][0]['parameters']['nodes']={'arbitrary':'graph'}
        response=client.post('/api/internal/media/compose',headers=AUTH,json=body)
        assert response.status_code==422 and 'arbitrary' not in response.text
