import asyncio
import httpx
import pytest
from app.media_api.review_console import OperatorSession,create_review_console
from app.media_api.reviews import RegenerationRequest
from app.image_manager.repository import RepositoryError
from test_generation_lifecycle import runtime
from test_review_access import pending


def test_local_session_is_single_use_expires_and_requires_csrf():
    clock=[1000];session=OperatorSession(clock=lambda:clock[0]);grant=session.grant
    with pytest.raises(RepositoryError):session.verify(None)
    session.exchange(grant)
    with pytest.raises(RepositoryError):session.exchange(grant)
    with pytest.raises(RepositoryError,match='CSRF'):session.verify(session.cookie,mutation=True)
    session.verify(session.cookie,session.csrf,mutation=True)
    clock[0]+=3601
    with pytest.raises(RepositoryError):session.verify(session.cookie)


def test_console_auth_csrf_revocation_and_body_role_cannot_grant_access(runtime,tmp_path):
    r,job,asset,service,decision=pending(runtime)
    app,session=create_review_console(service,tmp_path)
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1:8766') as client:
            assert (await client.get('/api/reviewer/pending')).status_code==401
            assert (await client.post('/api/reviewer/session',json={'grant':session.grant},headers={'Origin':'http://evil.example'})).status_code==403
            assert (await client.get('/api/reviewer/pending',headers={'Host':'evil.example:8766'})).status_code==403
            response=await client.post('/api/reviewer/session',json={'grant':session.grant},headers={'Origin':'http://127.0.0.1:8766'})
            assert response.status_code==200 and 'HttpOnly' in response.headers['set-cookie']
            csrf=response.json()['csrf']
            assert (await client.get('/api/reviewer/pending')).json()[0]['asset_id']==asset['asset_id']
            assert (await client.post('/api/reviewer/decisions',json=decision.model_dump())).status_code==403
            headers={'X-Review-CSRF':csrf,'Origin':'http://127.0.0.1:8766'}
            assert (await client.post('/api/reviewer/decisions',json={**decision.model_dump(),'role':'admin'},headers=headers)).status_code==422
            original=await client.get('/api/reviewer/assets/'+asset['asset_id']+'/content')
            assert original.status_code==200 and original.headers['cache-control']=='no-store'
            assert (await client.post('/api/reviewer/decisions',json=decision.model_dump(),headers=headers)).json()['quality_status']=='ACCEPTED'
            assert (await client.delete('/api/reviewer/session',headers=headers)).status_code==200
            assert (await client.get('/api/reviewer/pending')).status_code==401
    asyncio.run(run())


def test_regeneration_is_idempotent_records_only_and_deleted_scope_wins(runtime):
    r,job,asset,service,decision=pending(runtime)
    request=RegenerationRequest(request_id='regen_request1',asset_id=asset['asset_id'],expected_asset_version=1,reason='Composition needs revision')
    result=service.request_regeneration(request,'local_quality_reviewer')
    assert result['status']=='AWAITING_CONTEXT_COMMIT' and not result['generation_started']
    assert service.request_regeneration(request,'local_quality_reviewer')==result
    with pytest.raises(RepositoryError,match='CONFLICT'):service.request_regeneration(request.model_copy(update={'reason':'Different'}),'local_quality_reviewer')
    with r['repository'].connection() as con:
        assert con.execute('SELECT count(*) FROM generation_jobs').fetchone()[0]==1
        assert con.execute('SELECT count(*) FROM review_regeneration_requests').fetchone()[0]==1
    r['repository'].delete_scope('scope_a','delete_regen')
    with pytest.raises(RepositoryError):service.request_regeneration(request,'local_quality_reviewer')
