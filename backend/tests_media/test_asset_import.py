import asyncio
import httpx
import pytest
from app.image_manager.compose import AssetStore
from app.image_manager.repository import RepositoryError
from app.image_manager.storage_schema import SCHEMA
from app.media_api.asset_import import import_background
from app.media_api.firebase_accounts import FirebaseAccountBinding
from app.media_api.schemas import RegisterScope
from app.media_bootstrap import Settings,create_app
from test_browser_asset_access import FakeVerifier,grant
from test_generation_lifecycle import png


def setup(repository,tmp_path):
    repository.register_scope(RegisterScope(scope_id='scope_import',kind='USER',principal_id='owner'))
    binding=FirebaseAccountBinding(uid='owner',owner_scope_id='scope_import',owner_epoch=1,auth_epoch=0,status='ACTIVE')
    assets=AssetStore(repository,tmp_path/'assets')
    rules={'location_id':'campus_courtyard','time_of_day':'afternoon','characters':[],'event_id':None,'ending_id':None}
    return binding,assets,rules


def test_import_is_dry_by_default_and_never_reapproves_or_reactivates_existing_asset(repository,tmp_path):
    binding,assets,rules=setup(repository,tmp_path);data=png((8,8))
    result=import_background(repository,assets,binding,data,rules)
    with repository.connection() as con:assert con.execute('SELECT count(*) FROM media_assets').fetchone()[0]==0
    assert result['status']=='DRY_RUN'
    result=import_background(repository,assets,binding,data,rules,apply=True)
    with repository.transaction() as con:con.execute("UPDATE media_assets SET quality_status='REJECTED',lifecycle='BLOCKED',version=4")
    existing=import_background(repository,assets,binding,data,rules,apply=True)
    assert existing['asset_id']==result['asset_id'] and existing['quality_status']=='REJECTED' and existing['lifecycle']=='BLOCKED' and existing['version']==4


def test_import_respects_deletion_journal_even_with_an_active_scope(repository,tmp_path):
    binding,assets,rules=setup(repository,tmp_path)
    with repository.connection() as con:
        con.executescript(SCHEMA)
        con.execute("INSERT INTO storage_deletions VALUES('scope_import','deleted',2,'COMPLETE','audit/deleted',0,NULL)")
    with pytest.raises(RepositoryError,match='REVOKED'):import_background(repository,assets,binding,png((8,8)),rules,apply=True)
    assert not list(assets.directory.rglob('*.png'))


def test_import_to_review_to_scene_catalog_and_versioned_original(repository,tmp_path):
    binding,assets,rules=setup(repository,tmp_path)
    imported=import_background(repository,assets,binding,png((8,8)),rules,apply=True)
    app=create_app(Settings(repository.path,generation_enabled=True,asset_directory=assets.directory),session_verifier=FakeVerifier({'Bearer owner':grant('owner','scope_import',frozenset({'media:review'}))}))
    async def run():
        async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            headers={'Authorization':'Bearer owner'};catalog='/api/assets/scene-catalog?style_id=experimental_photoreal_v1'
            assert (await client.get(catalog,headers=headers)).json()['assets']==[]
            pending=(await client.get('/api/media-review/pending',headers=headers)).json()
            assert pending[0]['asset_id']==imported['asset_id']
            decision={'review_id':'review_import','asset_id':imported['asset_id'],'expected_asset_version':1,'action':'QUALITY','decision':'APPROVE','reason':'Synthetic test only',
                'checks':{'scene_fit':True,'composition':True,'style':True}}
            assert (await client.post('/api/media-review/decisions',headers={**headers,'Origin':'http://test'},json=decision)).status_code==200
            item=(await client.get(catalog,headers=headers)).json()['assets'][0]
            response=await client.get(item['content_path'],params={'expected_version':item['version']},headers=headers)
            assert response.status_code==200 and response.content.startswith(b'\x89PNG')
    asyncio.run(run())
