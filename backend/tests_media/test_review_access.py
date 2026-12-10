from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi.testclient import TestClient
from app.media_bootstrap import Settings,create_app
from app.media_api.reviews import ReviewDecision,ReviewService
from app.image_manager.repository import RepositoryError
from test_generation_lifecycle import runtime  # shared isolated generation fixture, no real GPU


def pending(runtime):
    r=runtime; job=r['commit'](r['prepare']())[0]; worker=r['worker'](); worker.tick(); worker.tick()
    with r['repository'].connection() as con: asset=dict(con.execute('SELECT * FROM media_assets WHERE job_id=?',(job,)).fetchone())
    service=ReviewService(r['repository'],r['assets'],r['queue'])
    request=ReviewDecision(review_id='review1',asset_id=asset['asset_id'],expected_asset_version=1,action='QUALITY',decision='APPROVE',
        reason='Test fixture reviewed',checks={'scene_fit':True,'composition':True,'style':True})
    return r,job,asset,service,request


def test_quality_approval_is_idempotent_private_and_applies_only_to_its_context(runtime):
    r,job,asset,service,request=pending(runtime)
    first=service.decide(request,'reviewer_a'); head=r['repository'].get_head('ctx_gen_0')
    assert first['quality_status']=='ACCEPTED' and first['visibility']=='PRIVATE' and first['reuse_scope']=='OWNER'
    assert first['presentation']=='APPLIED' and head.elements[0].asset_id==asset['asset_id']
    assert service.decide(request,'reviewer_a')==first; assert r['repository'].get_head('ctx_gen_0')==head
    with r['repository'].connection() as con:
        assert con.execute('SELECT count(*) FROM asset_reviews').fetchone()[0]==1
        assert con.execute('SELECT count(*) FROM asset_events').fetchone()[0]==1
        import json
        assert json.loads(con.execute('SELECT result_json FROM asset_reviews').fetchone()[0])['checks']==request.checks


def test_missing_quality_checks_and_stale_versions_are_rejected(runtime):
    r,job,asset,service,request=pending(runtime)
    with pytest.raises(RepositoryError,match='INCOMPLETE'): service.decide(request.model_copy(update={'checks':{}}),'reviewer')
    service.decide(request,'reviewer')
    with pytest.raises(RepositoryError,match='VERSION_CONFLICT'):
        service.decide(request.model_copy(update={'review_id':'stale'}),'reviewer')


def test_quality_rejection_keeps_fallback_and_never_publishes(runtime):
    r,job,asset,service,request=pending(runtime)
    result=service.decide(request.model_copy(update={'decision':'REJECT','reason':'Composition unsuitable'}),'reviewer')
    assert result['quality_status']=='REJECTED' and result['reuse_scope']=='NONE'
    head=r['repository'].get_head('ctx_gen_0'); assert head.elements[0].asset_id=='fixture_background' and job not in head.pending_job_ids


def test_share_review_is_separate_from_quality_and_does_not_automatically_publish(runtime):
    r,job,asset,service,request=pending(runtime)
    share=request.model_copy(update={'action':'SHARE','review_id':'share1'})
    with pytest.raises(RepositoryError,match='QUALITY_APPROVAL_REQUIRED'): service.decide(share,'reviewer')
    quality=service.decide(request,'reviewer')
    result=service.decide(share.model_copy(update={'expected_asset_version':quality['asset_version']}),'reviewer')
    assert result['share_approved'] and result['visibility']=='PRIVATE' and result['reuse_scope']=='OWNER'


def test_blocking_asset_removes_reuse_and_old_review_cannot_reapply_it(runtime):
    r,job,asset,service,request=pending(runtime); approved=service.decide(request,'reviewer')
    blocked=service.decide(request.model_copy(update={'review_id':'block1','action':'BLOCK','expected_asset_version':approved['asset_version']}),'reviewer')
    assert blocked['lifecycle']=='BLOCKED' and blocked['reuse_scope']=='NONE'
    assert r['repository'].get_head('ctx_gen_0').elements[0].asset_id!=asset['asset_id']
    with pytest.raises(RepositoryError): r['assets'].apply_accepted(job,asset['asset_id'],blocked['asset_version'])
    assert service.decide(request,'reviewer')['asset_version']==approved['asset_version']
    with pytest.raises(RepositoryError,match='REVIEW_ID_CONFLICT'):
        service.decide(request.model_copy(update={'reason':'different payload'}),'reviewer')


def test_cancelled_or_deleted_job_cannot_be_approved_late(runtime):
    r,job,asset,service,request=pending(runtime); r['queue'].cancel(job,'scope_a',1)
    with pytest.raises(RepositoryError,match='JOB_CANCELLED|ASSET_VERSION_CONFLICT'): service.decide(request,'reviewer')
    r['repository'].delete_scope('scope_a','deleted_review')
    with pytest.raises(RepositoryError,match='SCOPE_INACTIVE'): service.decide(request,'reviewer')


def test_concurrent_reviews_of_same_revision_allow_only_one_decision(runtime):
    r,job,asset,service,request=pending(runtime)
    def decide(index):
        try: service.decide(request.model_copy(update={'review_id':f'concurrent_{index}'}),'reviewer'); return True
        except RepositoryError: return False
    with ThreadPoolExecutor(2) as pool: results=list(pool.map(decide,[1,2]))
    assert sum(results)==1


def test_internal_service_or_browser_cannot_self_assign_reviewer_role(tmp_path):
    settings=Settings(tmp_path/'media.sqlite',internal_token='internal-only',generation_enabled=True,reviewer_token='review-only')
    body={'review_id':'review1','asset_id':'absent','expected_asset_version':1,'action':'QUALITY','decision':'APPROVE','reason':'test'}
    with TestClient(create_app(settings)) as client:
        route='/api/internal/media/reviews'
        assert client.post(route,json=body).status_code==401
        assert client.post(route,json=body,headers={'Authorization':'Bearer internal-only'}).status_code==401
        assert client.post(route,json=body,headers={'Authorization':'Bearer review-only','Origin':'http://127.0.0.1:5173'}).status_code==403
        assert client.post(route,json={**body,'role':'reviewer'},headers={'Authorization':'Bearer review-only'}).status_code==422
        assert client.post(route,json=body,headers={'Authorization':'Bearer review-only'}).status_code==404


def test_review_original_access_is_audited_and_blocked_asset_is_not_readable(runtime):
    r,job,asset,service,request=pending(runtime)
    assert service.pending()[0]['asset_id']==asset['asset_id']
    assert service.original(asset['asset_id'],'reviewer').is_file()
    with r['repository'].connection() as con: assert con.execute('SELECT count(*) FROM review_access_audit').fetchone()[0]==1
    result=service.decide(request.model_copy(update={'action':'BLOCK'}),'reviewer')
    with pytest.raises(RepositoryError,match='NOT_FOUND'): service.original(asset['asset_id'],'reviewer')
    assert service.pending()==[]


def test_reviewer_and_internal_tokens_cannot_be_the_same(tmp_path):
    with pytest.raises(ValueError,match='separate'):
        Settings(tmp_path/'media.sqlite',internal_token='same',reviewer_token='same')


def test_revoking_public_share_falls_back_only_other_scope_presentations(runtime):
    from app.media_api.schemas import RegisterScope,PrepareRequest,CommitEvent
    r,job,asset,service,request=pending(runtime); approved=service.decide(request,'reviewer')
    with r['repository'].transaction() as con:
        con.execute("UPDATE media_assets SET visibility='PUBLIC',share_approved=1,reuse_scope='PUBLIC' WHERE asset_id=?",(asset['asset_id'],))
    r['repository'].register_scope(RegisterScope(scope_id='scope_b',kind='SESSION',principal_id='principal_b'))
    original=r['repository'].get_head('ctx_gen_0')
    body={k:v for k,v in original.model_dump().items() if k not in ('context_id','composition_id','composition_revision')}; body['session_id']='session_b'
    prepared=PrepareRequest(candidate_id='public_b',owner_scope='scope_b',owner_epoch=1,body=body)
    candidate=r['repository'].prepare(prepared)
    event=CommitEvent(**{key:body[key] for key in ('session_id','state_version','scene_id','scene_revision')},commit_event_id='public_b_commit',
        context_id='public_ctx_b',candidate_id=candidate.candidate_id,payload_hash=candidate.payload_hash,owner_scope='scope_b',owner_epoch=1)
    r['repository'].receive_commit(event)
    service.decide(request.model_copy(update={'review_id':'revoke','action':'SHARE','decision':'REJECT','expected_asset_version':approved['asset_version']}),'reviewer')
    assert r['repository'].get_head('ctx_gen_0')==original
    assert r['repository'].get_head('public_ctx_b').elements[0].asset_id!=asset['asset_id']
