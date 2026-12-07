import asyncio
import hashlib
import io
import httpx
import pytest
from app.image_manager.compose import AssetStore
from app.image_manager.repository import RepositoryError
from app.image_manager.storage_schema import SCHEMA
from app.media_api.asset_import import import_background
from app.media_api.asset_import import import_image
from app.media_api.assets import AssetQueries
from PIL import Image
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


@pytest.mark.parametrize('character',[False,True])
def test_import_to_review_to_scene_catalog_and_versioned_original(repository,tmp_path,character):
    binding,assets,rules=setup(repository,tmp_path)
    if character:
        data,rules,source=character_input(rules)
        imported=import_image(repository,assets,binding,data,rules,purpose='CHARACTER',source=source,apply=True)
    else:imported=import_background(repository,assets,binding,png((8,8)),rules,apply=True)
    app=create_app(Settings(repository.path,generation_enabled=True,asset_directory=assets.directory),session_verifier=FakeVerifier({'Bearer owner':grant('owner','scope_import',frozenset({'media:review'}))}))
    async def run():
        async with app.router.lifespan_context(app),httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            headers={'Authorization':'Bearer owner'};catalog='/api/assets/scene-catalog?style_id=experimental_photoreal_v1'
            assert (await client.get(catalog,headers=headers)).json()['assets']==[]
            pending=(await client.get('/api/media-review/pending',headers=headers)).json()
            assert pending[0]['asset_id']==imported['asset_id']
            decision={'review_id':'review_import','asset_id':imported['asset_id'],'expected_asset_version':1,'action':'QUALITY','decision':'APPROVE','reason':'Synthetic test only',
                'checks':{'scene_fit':True,'composition':True,'style':True,'appearance':True,'anatomy':True,'alpha':True}}
            assert (await client.post('/api/media-review/decisions',headers={**headers,'Origin':'http://test'},json=decision)).status_code==200
            item=(await client.get(catalog,headers=headers)).json()['assets'][0]
            response=await client.get(item['content_path'],params={'expected_version':item['version']},headers=headers)
            assert response.status_code==200 and response.content.startswith(b'\x89PNG')
            assert (await client.get(item['content_path'],params={'expected_version':1},headers=headers)).status_code==409
            assert (await client.get(item['content_path'])).status_code==401
    asyncio.run(run())


def character_input(rules):
    image=Image.new('RGBA',(8,8),(50,50,50,255));image.putpixel((0,0),(0,0,0,0))
    out=io.BytesIO();image.save(out,format='PNG');data=out.getvalue()
    rules={**rules,'characters':[{'character_id':'character_main','appearance_id':'candidate_v1','emotion':'neutral','outfit_id':'outfit_v1','pose':'standing'}]}
    source={'run_id':'experiment_one','workflow_sha256':'a'*64,'image_sha256':hashlib.sha256(data).hexdigest(),
            'model_hashes':{'example.safetensors':'b'*64},'parameters':{'seed':1}}
    return data,rules,source


@pytest.mark.parametrize('external', [False, True])
def test_character_import_preserves_private_evidence_and_is_idempotent(repository,tmp_path,external):
    binding,assets,rules=setup(repository,tmp_path);data,rules,source=character_input(rules)
    if external:
        source = {
            'source_type': 'EXTERNAL_ARCHIVE',
            'provider': 'chatgpt',
            'archive_sha256': 'c' * 64,
            'archive_member': 'characters/casual/candidate.png',
            'image_sha256': source['image_sha256'],
        }
    first=import_image(repository,assets,binding,data,rules,purpose='CHARACTER',source=source,apply=True)
    second=import_image(repository,assets,binding,data,rules,purpose='CHARACTER',source=source,apply=True)
    assert first['asset_id']==second['asset_id'] and second['status']=='EXISTING'
    query=AssetQueries(repository,assets)
    detail=query.info(first['asset_id'],binding.owner_scope_id,1)
    assert detail['owner']['imported_generation']==source
    assert first['quality_status']=='REVIEW_PENDING' and first['reuse_scope']=='NONE' and first['visibility']=='PRIVATE'
    assert query.list(binding.owner_scope_id,1,scene_projection=True)['assets']==[]
    assert len(list(assets.directory.rglob('*.png')))==1
    with pytest.raises(RepositoryError):query.info(first['asset_id'],'scope_a',1)


@pytest.mark.parametrize('failure',['opaque','hash','rules','evidence'])
def test_character_import_rejects_unusable_or_unattributed_input(repository,tmp_path,failure):
    binding,assets,rules=setup(repository,tmp_path);data,rules,source=character_input(rules)
    if failure=='opaque':data=png((8,8));source['image_sha256']=hashlib.sha256(data).hexdigest()
    if failure=='hash':source['image_sha256']='c'*64
    if failure=='rules':rules['characters']=[]
    if failure=='evidence':source=None
    with pytest.raises(RepositoryError):import_image(repository,assets,binding,data,rules,purpose='CHARACTER',source=source,apply=True)
    with repository.connection() as con:assert con.execute('SELECT count(*) FROM media_assets').fetchone()[0]==0
    assert not list(assets.directory.rglob('*.png'))
