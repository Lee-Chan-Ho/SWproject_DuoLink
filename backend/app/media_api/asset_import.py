"""Operator-only local PNG import. Never grants quality/public approval or starts generation."""
import hashlib
import io
import re
from typing import Annotated, Literal
from pydantic import Field, TypeAdapter
from PIL import Image
from app.image_manager.file_guard import asset_guard
from app.image_manager.repository import RepositoryError,canonical,digest
from app.media_api.assets import AssetSceneRules
from app.media_api.schemas import ContractModel, Digest, Identifier


class GeneratedImageSource(ContractModel):
    """Recorded experiment evidence, never a claim of current B scene commitment."""
    run_id: Identifier
    workflow_sha256: Digest
    image_sha256: Digest
    model_hashes: Annotated[dict[str, Digest], Field(min_length=1, max_length=16)]
    parameters: dict


class ExternalImageSource(ContractModel):
    """Evidence for an externally generated PNG delivered in an archive."""
    source_type: Literal['EXTERNAL_ARCHIVE']
    provider: Identifier
    archive_sha256: Digest
    archive_member: Annotated[str, Field(max_length=512, pattern=r'^[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*\.png$')]
    image_sha256: Digest


IMAGE_SOURCE = TypeAdapter(GeneratedImageSource | ExternalImageSource)


IMPORT_SCHEMA = '''CREATE TABLE IF NOT EXISTS imported_image_sources (
 asset_id TEXT PRIMARY KEY REFERENCES media_assets(asset_id) ON DELETE CASCADE,
 source_json TEXT NOT NULL
);'''


def _scope(repository,con,binding):
    if binding.status!='ACTIVE':raise RepositoryError('ACCOUNT_NOT_ACTIVE',403)
    scope=repository.scope(con,binding.owner_scope_id,epoch=binding.owner_epoch)
    if scope['kind']!='USER' or scope['principal_id']!=binding.uid or scope['auth_epoch']!=binding.auth_epoch:raise RepositoryError('ACCOUNT_SCOPE_REVOKED',403)
    if con.execute("SELECT 1 FROM sqlite_master WHERE name='storage_deletions'").fetchone() and con.execute('SELECT 1 FROM storage_deletions WHERE scope_id=?',(binding.owner_scope_id,)).fetchone():
        raise RepositoryError('ACCOUNT_SCOPE_REVOKED',403)


def import_background(repository,assets,binding,data,rules,*,style_id='experimental_photoreal_v1',apply=False):
    return import_image(repository,assets,binding,data,rules,purpose='BACKGROUND',style_id=style_id,apply=apply)


def import_image(repository,assets,binding,data,rules,*,purpose: Literal['BACKGROUND','CHARACTER','CHARACTER_VARIANT','EVENT'],
                 source=None,style_id='experimental_photoreal_v1',apply=False):
    metadata=AssetSceneRules.model_validate(rules)
    if purpose not in ('BACKGROUND','CHARACTER','CHARACTER_VARIANT','EVENT'):raise RepositoryError('IMPORT_PURPOSE_INVALID',422)
    if purpose=='BACKGROUND' and metadata.characters:raise RepositoryError('BACKGROUND_HAS_CHARACTERS',422)
    character=purpose in ('CHARACTER','CHARACTER_VARIANT')
    if character and len(metadata.characters)!=1:raise RepositoryError('CHARACTER_RULES_REQUIRED',422)
    if len({c.character_id for c in metadata.characters})!=len(metadata.characters):raise RepositoryError('DUPLICATE_CHARACTER',422)
    if purpose=='EVENT' and not (metadata.event_id or metadata.ending_id):raise RepositoryError('EVENT_RULES_REQUIRED',422)
    if not isinstance(style_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',style_id):raise RepositoryError('INVALID_STYLE',422)
    provenance = IMAGE_SOURCE.validate_python(source) if source is not None else None
    if provenance and len(canonical(provenance.model_dump()).encode('utf-8'))>65536:raise RepositoryError('SOURCE_METADATA_LIMIT',422)
    if purpose!='BACKGROUND' and provenance is None:raise RepositoryError('GENERATION_EVIDENCE_REQUIRED',422)
    if not 0<len(data)<=32*1024*1024:raise RepositoryError('IMAGE_BYTES_LIMIT',422)
    with Image.open(io.BytesIO(data)) as picture:
        if picture.format!='PNG' or picture.width*picture.height>8_294_400:raise RepositoryError('IMAGE_FORMAT_OR_SIZE',422)
        picture.load()
        if character and ('A' not in picture.getbands() or picture.getchannel('A').getextrema()[0]>=255):
            raise RepositoryError('CHARACTER_ALPHA_REQUIRED',422)
    sha=hashlib.sha256(data).hexdigest()
    if provenance and provenance.image_sha256!=sha:raise RepositoryError('SOURCE_HASH_MISMATCH',422)
    identity={'origin':'LOCAL_IMPORT','sha256':sha,'rules':metadata.model_dump(),'style_id':style_id}
    # Preserve the identity of the already imported backgrounds.
    if purpose!='BACKGROUND':identity['purpose']=purpose
    intent=digest(identity)
    asset_id='imported_'+digest({'owner':binding.owner_scope_id,'epoch':binding.owner_epoch,'intent':intent})
    with repository.connection() as con:_scope(repository,con,binding)
    if not apply:return {'asset_id':asset_id,'status':'DRY_RUN','sha256':sha,'generation_started':False}
    with asset_guard(assets.directory):
        with repository.connection() as con:
            _scope(repository,con,binding)
            previous=con.execute('SELECT quality_status,lifecycle,version FROM media_assets WHERE asset_id=?',(asset_id,)).fetchone()
            if previous:return {'asset_id':asset_id,'status':'EXISTING','quality_status':previous['quality_status'],'lifecycle':previous['lifecycle'],'version':previous['version'],'generation_started':False}
        output=assets.write_output('localimport'+asset_id.removeprefix('imported_'),purpose.lower().replace('_',''),data,require_alpha=character)
        with repository.connection() as con:con.executescript(IMPORT_SCHEMA)
        with repository.transaction() as con:
            _scope(repository,con,binding)
            con.execute('''INSERT INTO media_assets(asset_id,owner_scope,owner_epoch,purpose,intent_hash,semantic_json,style_id,
                file_path,sha256,bytes,width,height,mode,transparent) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                (asset_id,binding.owner_scope_id,binding.owner_epoch,purpose,intent,canonical(metadata.model_dump()),style_id,
                 *[output[key] for key in ('file_path','sha256','bytes','width','height','mode')],int(output['transparent'])))
            if provenance:
                con.execute('INSERT INTO imported_image_sources VALUES(?,?)',(asset_id,canonical(provenance.model_dump())))
    return {'asset_id':asset_id,'status':'IMPORTED','quality_status':'REVIEW_PENDING','visibility':'PRIVATE','reuse_scope':'NONE','generation_started':False}
