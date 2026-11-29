"""Operator-only local PNG import. Never grants quality/public approval or starts generation."""
import hashlib
import io
from PIL import Image
from app.image_manager.file_guard import asset_guard
from app.image_manager.repository import RepositoryError,canonical,digest
from app.media_api.assets import AssetSceneRules


def _scope(repository,con,binding):
    if binding.status!='ACTIVE':raise RepositoryError('ACCOUNT_NOT_ACTIVE',403)
    scope=repository.scope(con,binding.owner_scope_id,epoch=binding.owner_epoch)
    if scope['kind']!='USER' or scope['principal_id']!=binding.uid or scope['auth_epoch']!=binding.auth_epoch:raise RepositoryError('ACCOUNT_SCOPE_REVOKED',403)
    if con.execute("SELECT 1 FROM sqlite_master WHERE name='storage_deletions'").fetchone() and con.execute('SELECT 1 FROM storage_deletions WHERE scope_id=?',(binding.owner_scope_id,)).fetchone():
        raise RepositoryError('ACCOUNT_SCOPE_REVOKED',403)


def import_background(repository,assets,binding,data,rules,*,style_id='experimental_photoreal_v1',apply=False):
    metadata=AssetSceneRules.model_validate(rules)
    if metadata.characters:raise RepositoryError('BACKGROUND_HAS_CHARACTERS',422)
    if not 0<len(data)<=32*1024*1024:raise RepositoryError('IMAGE_BYTES_LIMIT',422)
    with Image.open(io.BytesIO(data)) as picture:
        if picture.format!='PNG' or picture.width*picture.height>8_294_400:raise RepositoryError('IMAGE_FORMAT_OR_SIZE',422)
        picture.load()
    sha=hashlib.sha256(data).hexdigest()
    intent=digest({'origin':'LOCAL_IMPORT','sha256':sha,'rules':rules,'style_id':style_id})
    asset_id='imported_'+digest({'owner':binding.owner_scope_id,'epoch':binding.owner_epoch,'intent':intent})
    with repository.connection() as con:_scope(repository,con,binding)
    if not apply:return {'asset_id':asset_id,'status':'DRY_RUN','sha256':sha,'generation_started':False}
    with asset_guard(assets.directory):
        with repository.connection() as con:
            _scope(repository,con,binding)
            previous=con.execute('SELECT quality_status,lifecycle,version FROM media_assets WHERE asset_id=?',(asset_id,)).fetchone()
            if previous:return {'asset_id':asset_id,'status':'EXISTING','quality_status':previous['quality_status'],'lifecycle':previous['lifecycle'],'version':previous['version'],'generation_started':False}
        output=assets.write_output('localimport'+asset_id.removeprefix('imported_'),'background',data)
        with repository.transaction() as con:
            _scope(repository,con,binding)
            con.execute('''INSERT INTO media_assets(asset_id,owner_scope,owner_epoch,purpose,intent_hash,semantic_json,style_id,
                file_path,sha256,bytes,width,height,mode,transparent) VALUES(?,?,?,'BACKGROUND',?,?,?,?,?,?,?,?,?,?)''',
                (asset_id,binding.owner_scope_id,binding.owner_epoch,intent,canonical(metadata.model_dump()),style_id,
                 *[output[key] for key in ('file_path','sha256','bytes','width','height','mode')],int(output['transparent'])))
    return {'asset_id':asset_id,'status':'IMPORTED','quality_status':'REVIEW_PENDING','visibility':'PRIVATE','reuse_scope':'NONE','generation_started':False}
