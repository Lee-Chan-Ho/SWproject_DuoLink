import asyncio
import json
import httpx
from test_browser_asset_access import runtime, accepted, app_for, FakeVerifier, grant
from app.media_api.schemas import RegisterScope


def test_scene_catalog_uses_verified_identity_and_only_safe_approved_reusable_metadata(runtime):
    r=runtime;asset=accepted(r)
    r['repository'].register_scope(RegisterScope(scope_id='scope_b',kind='SESSION',principal_id='principal_b'))
    app=app_for(r,FakeVerifier({'Bearer own':grant(),'Bearer other':grant('principal_b','scope_b')}))
    async def run():
        async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            path='/api/assets/scene-catalog?style_id=experimental_photoreal_v1'
            own={'Authorization':'Bearer own'};other={'Authorization':'Bearer other'}
            assert (await client.get(path)).status_code==401
            page=(await client.get(path,headers=own)).json()
            assert page['principal_id']=='principal_a' and page['auth_epoch']==0
            item=page['assets'][0]
            assert item['asset_id']==asset['asset_id'] and item['own'] and item['scene_rules']['characters']==[]
            assert all(key not in item for key in ('owner','owner_scope','file_path','prompt','sha256'))
            assert (await client.get(path,headers=other)).json()['assets']==[]
            assert (await client.get(path+'&owner_scope=scope_a',headers=other)).status_code==403
            assert (await client.get(path.replace('experimental_photoreal_v1','other_style'),headers=own)).json()['assets']==[]
            with r['repository'].transaction() as con:con.execute("UPDATE media_assets SET visibility='PUBLIC',share_approved=1,reuse_scope='PUBLIC'")
            shared=(await client.get(path,headers=other)).json()['assets'][0]
            assert not shared['own'] and 'owner' not in shared
            with r['repository'].transaction() as con:con.execute("UPDATE media_assets SET quality_status='REVIEW_PENDING'")
            assert (await client.get(path,headers=own)).json()['assets']==[]
            with r['repository'].transaction() as con:con.execute("UPDATE media_assets SET quality_status='ACCEPTED',semantic_json=?",(json.dumps({'prompt':'never_return_this'}),))
            response=await client.get(path,headers=own)
            assert response.json()['assets']==[] and 'never_return_this' not in response.text
    asyncio.run(run())


def test_scene_content_pins_version_and_rechecks_access(runtime):
    r=runtime;asset=accepted(r);app=app_for(r,FakeVerifier({'Bearer own':grant()}))
    async def run():
        async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            headers={'Authorization':'Bearer own'};base='/api/assets/'+asset['asset_id']
            version=(await client.get(base,headers=headers)).json()['version']
            assert (await client.get(base+'/content',params={'expected_version':version},headers=headers)).status_code==200
            with r['repository'].transaction() as con:con.execute('UPDATE media_assets SET version=version+1')
            response=await client.get(base+'/content',params={'expected_version':version},headers=headers)
            assert response.status_code==409 and response.json()['code']=='ASSET_VERSION_CONFLICT'
            assert (await client.get(base+'/content',params={'expected_version':0},headers=headers)).status_code==422
            assert (await client.get(base+'/content',params={'expected_version':version+1},headers=headers)).status_code==200
            with r['repository'].transaction() as con:con.execute("UPDATE media_assets SET lifecycle='BLOCKED'")
            assert (await client.get(base+'/content',params={'expected_version':version+1},headers=headers)).status_code==404
    asyncio.run(run())


def test_scene_catalog_keeps_opaque_or_malformed_character_assets_out(runtime):
    from app.media_api.assets import AssetQueries
    r=runtime;accepted(r)
    queries=AssetQueries(r['repository'],r['assets'])
    with r['repository'].transaction() as con:
        row=con.execute('SELECT semantic_json FROM media_assets').fetchone()
        rules=json.loads(row[0]);rules['characters']=[{'character_id':'character_main','appearance_id':'appearance_fixture','emotion':'calm','outfit_id':'outfit_fixture','pose':'standing'}]
        con.execute("UPDATE media_assets SET purpose='CHARACTER',semantic_json=?",(json.dumps(rules),))
    assert queries.list('scope_a',1,style_id='experimental_photoreal_v1',scene_projection=True)['assets']==[]
