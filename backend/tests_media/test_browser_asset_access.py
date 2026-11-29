import asyncio
import time
import httpx
from app.media_bootstrap import Settings,create_app
from app.media_api.access import VerifiedSession
from app.image_manager.repository import RepositoryError
from app.media_api.schemas import RegisterScope
from test_generation_lifecycle import runtime,accept_fixture


class FakeVerifier:
    def __init__(self,grants):self.grants=grants
    async def verify(self,request):
        grant=self.grants.get(request.headers.get('authorization'))
        if grant is None:raise RepositoryError('UNAUTHORIZED',401)
        return grant


def app_for(r,verifier=None):
    return create_app(Settings(r['repository'].path,generation_enabled=True,asset_directory=r['assets'].directory),session_verifier=verifier)


def accepted(r):
    job=r['commit'](r['prepare']())[0];worker=r['worker']();worker.tick();worker.tick()
    return accept_fixture(r,job)


def test_admin_unapproved_filter_includes_pending_and_rejected_before_paging(runtime):
    from app.media_api.admin import AdminQueries
    asset=accepted(runtime);repository=runtime['repository']
    with repository.transaction() as con:
        original=dict(con.execute('SELECT * FROM media_assets WHERE asset_id=?',(asset['asset_id'],)).fetchone())
        for identifier,status in [('quality_a','REVIEW_PENDING'),('quality_b','REJECTED'),('quality_c','ACCEPTED')]:
            row={**original,'asset_id':identifier,'quality_status':status,'job_id':None,'output_node':None}
            columns=','.join(row);placeholders=','.join('?' for _ in row)
            con.execute(f'INSERT INTO media_assets({columns}) VALUES({placeholders})',list(row.values()))
    queries=AdminQueries(repository)
    page=queries.list(quality='UNAPPROVED',limit=1)
    assert [row['asset_id'] for row in page['assets']]==['quality_a'] and page['next_after']=='quality_a'
    page=queries.list(quality='UNAPPROVED',after=page['next_after'],limit=1)
    assert [row['asset_id'] for row in page['assets']]==['quality_b'] and page['next_after'] is None
    assert all(row['quality_status']=='ACCEPTED' for row in queries.list(quality='ACCEPTED')['assets'])
    assert [row['asset_id'] for row in queries.list(quality='REJECTED')['assets']]==['quality_b']


def grant(principal='principal_a',scope='scope_a',caps=frozenset(),expires=None):
    return VerifiedSession(principal,0,scope,1,time.time()+3600 if expires is None else expires,caps)


def test_browser_routes_default_to_closed_even_with_role_or_owner_headers(runtime):
    app=app_for(runtime)
    async def run():
        async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            response=await client.get('/api/assets',headers={'Authorization':'Bearer admin','X-Role':'ADMIN','X-Owner-Scope':'scope_a'})
            assert response.status_code==503 and response.json()['code']=='SESSION_AUTH_NOT_CONFIGURED'
            assert response.headers['cache-control']=='private, no-store'
    asyncio.run(run())


def test_owner_download_and_public_projection_use_verified_scope(runtime):
    r=runtime;asset=accepted(r);r['repository'].register_scope(RegisterScope(scope_id='scope_b',kind='SESSION',principal_id='principal_b'))
    verifier=FakeVerifier({'Bearer owner':grant(),'Bearer other':grant('principal_b','scope_b')})
    app=app_for(r,verifier)
    async def run():
        async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            owner={'Authorization':'Bearer owner'};other={'Authorization':'Bearer other'};path='/api/assets/'+asset['asset_id']
            response=await client.get(path,headers=owner)
            assert response.status_code==200 and 'generation' in response.json()['owner']
            assert (await client.get(response.json()['content_path'],headers=owner)).content.startswith(b'\x89PNG')
            assert (await client.get(path+'?owner_scope=scope_a',headers=other)).status_code==403
            assert (await client.get(path,headers=other)).status_code==404
            with r['repository'].transaction() as con:con.execute("UPDATE media_assets SET visibility='PUBLIC',share_approved=1,reuse_scope='PUBLIC'")
            response=await client.get(path,headers=other)
            assert response.status_code==200 and 'owner' not in response.json() and 'prompt' not in response.text
            with r['repository'].transaction() as con:con.execute("UPDATE media_assets SET share_approved=0,visibility='PRIVATE',version=version+1")
            assert (await client.get(path+'/content',headers=other)).status_code==404
    asyncio.run(run())


def test_server_rechecks_expiry_principal_and_auth_epoch(runtime):
    r=runtime;accepted(r)
    verifier=FakeVerifier({'Bearer expired':grant(expires=time.time()-1),'Bearer wrong':grant('someone_else'),'Bearer valid':grant()})
    app=app_for(r,verifier)
    async def run():
        async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            for token in ('expired','wrong'):assert (await client.get('/api/assets',headers={'Authorization':'Bearer '+token})).status_code==401
            assert (await client.get('/api/assets',headers={'Authorization':'Bearer valid'})).status_code==200
            with r['repository'].transaction() as con:con.execute('UPDATE scopes SET auth_epoch=auth_epoch+1')
            assert (await client.get('/api/assets',headers={'Authorization':'Bearer valid'})).status_code==401
    asyncio.run(run())


def test_admin_catalog_requires_capability_and_audits_original_access(runtime):
    r=runtime;asset=accepted(r);verifier=FakeVerifier({'Bearer player':grant(),'Bearer admin':grant(caps=frozenset({'media:admin'}))})
    app=app_for(r,verifier)
    async def run():
        async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            admin={'Authorization':'Bearer admin'};base='/api/admin/media'
            assert (await client.get(base+'/assets',headers={'Authorization':'Bearer player','X-Role':'ADMIN'})).status_code==403
            response=await client.get(base+'/assets?purpose=BACKGROUND&quality=ACCEPTED',headers=admin)
            assert response.json()['assets'][0]['asset_id']==asset['asset_id'] and 'prompt' not in response.text
            assert (await client.get(base+'/assets?quality=anything',headers=admin)).status_code==422
            assert (await client.get(base+'/assets',params={'query':"' OR 1=1 --"},headers=admin)).json()['assets']==[]
            assert (await client.get(base+'/assets/'+asset['asset_id']+'/content',headers=admin)).status_code==200
            events=(await client.get(base+'/audit',headers=admin)).json()['events']
            assert len(events)==1 and events[0]['actor_id']=='principal_a'
            with r['repository'].transaction() as con:con.execute("UPDATE media_assets SET lifecycle='BLOCKED'")
            assert (await client.get(base+'/assets/'+asset['asset_id']+'/content',headers=admin)).status_code==404
    asyncio.run(run())


def test_verified_review_requires_role_origin_and_quality_only(runtime):
    from test_review_access import pending
    r,job,asset,service,decision=pending(runtime)
    verifier=FakeVerifier({'Bearer user':grant(),'Bearer reviewer':grant(caps=frozenset({'media:review'}))})
    app=app_for(r,verifier)
    async def run():
        async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            base='/api/media-review';headers={'Authorization':'Bearer reviewer','Origin':'http://test'}
            assert (await client.get(base+'/pending',headers={'Authorization':'Bearer user'})).status_code==403
            assert (await client.get('/api/auth/session',headers={'Authorization':'Bearer reviewer'})).json()['role']=='REVIEWER'
            assert (await client.post(base+'/decisions',json=decision.model_dump(),headers={'Authorization':'Bearer reviewer','Origin':'http://evil.example'})).status_code==403
            assert (await client.post(base+'/decisions',json={**decision.model_dump(),'action':'SHARE'},headers=headers)).status_code==403
            first=await client.post(base+'/decisions',json=decision.model_dump(),headers=headers)
            assert first.status_code==200 and first.json()['visibility']=='PRIVATE'
            assert (await client.post(base+'/decisions',json=decision.model_dump(),headers=headers)).json()==first.json()
            assert (await client.post(base+'/decisions',json={**decision.model_dump(),'review_id':'different_review'},headers=headers)).status_code==409
    asyncio.run(run())


def test_admin_search_supports_actual_generation_purposes(runtime):
    from app.media_api.admin import AdminQueries
    asset=accepted(runtime)
    queries=AdminQueries(runtime['repository'])
    for purpose in ('EVENT','POSTPROCESS'):
        with runtime['repository'].transaction() as con:
            con.execute('UPDATE media_assets SET purpose=? WHERE asset_id=?',(purpose,asset['asset_id']))
        assert queries.list(purpose=purpose)['assets'][0]['asset_id']==asset['asset_id']
        assert queries.list(purpose='CHARACTER')['assets']==[]
