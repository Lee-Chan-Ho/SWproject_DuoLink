"""B-facing asset projection. Browser session authentication remains owned by the B boundary."""
import hashlib
import json
import re
from pydantic import ValidationError
from app.media_api.schemas import ContractModel, Identifier, SceneCharacter
from app.image_manager.repository import RepositoryError


class AssetSceneRules(ContractModel):
    location_id: Identifier
    time_of_day: str
    characters: list[SceneCharacter]
    event_id: Identifier | None
    ending_id: Identifier | None


class AssetQueries:
    def __init__(self,repository,assets,recovery=None):self.repository,self.assets,self.recovery=repository,assets,recovery

    @staticmethod
    def public(row):
        try:rules=AssetSceneRules.model_validate(json.loads(row['semantic_json'])).model_dump()
        except (ValidationError,ValueError,TypeError):rules=None
        return {'asset_id':row['asset_id'],'version':row['version'],'visibility':row['visibility'],'scene_rules':rules,
            'purpose':row['purpose'],'width':row['width'],'height':row['height'],
            'style_id':row['style_id'],'rendering_tags':{'mode':row['mode'],'transparent':bool(row['transparent'])},
            'content_path':'/api/assets/'+row['asset_id']+'/content' if row['quality_status']=='ACCEPTED' else None}

    def info(self,asset_id,owner_scope,owner_epoch):
        with self.repository.connection() as con:
            row=con.execute('SELECT * FROM media_assets WHERE asset_id=?',(asset_id,)).fetchone()
            self.assets._authorized(con,row,owner_scope,owner_epoch,accepted=False);row=dict(row)
            result=self.public(row)
            if row['owner_scope']==owner_scope:
                status='LOCAL'
                if con.execute("SELECT 1 FROM sqlite_master WHERE name='upload_jobs'").fetchone():
                    job=con.execute('SELECT status FROM upload_jobs WHERE asset_id=? AND expected_version=?',(asset_id,row['version'])).fetchone()
                    if job:status=job['status']
                plan=con.execute('SELECT plan_json FROM generation_jobs WHERE job_id=?',(row['job_id'],)).fetchone() if row['job_id'] else None
                provenance=json.loads(plan[0]) if plan else None
                imported=None
                if con.execute("SELECT 1 FROM sqlite_master WHERE name='imported_image_sources'").fetchone():
                    source=con.execute('SELECT source_json FROM imported_image_sources WHERE asset_id=?',(asset_id,)).fetchone()
                    imported=json.loads(source[0]) if source else None
                result['owner']={'asset_version':row['version'],'quality_status':row['quality_status'],'visibility':row['visibility'],
                    'share_approved':bool(row['share_approved']),'reuse_scope':row['reuse_scope'],'sync_status':status,
                    'label':'공유 자산' if row['visibility']=='PUBLIC' else '개인 자산',
                    'imported_generation':imported,
                    'generation':{'workflow_id':provenance['workflow_id'],'workflow_version':provenance['workflow_version'],
                        'parameters':provenance['parameters'],'template_sha256':provenance['template_sha256']} if provenance else None}
            return result

    def list(self,owner_scope,owner_epoch,*,after=None,limit=30,style_id=None,scene_projection=False):
        if not 1<=limit<=100:raise RepositoryError('INVALID_PAGE_LIMIT',422)
        if style_id is not None and not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',style_id):raise RepositoryError('INVALID_STYLE',422)
        extra=[];parameters=[after or '',owner_scope,owner_epoch]
        if style_id is not None:extra.append('a.style_id=?');parameters.append(style_id)
        if scene_projection:
            extra.append("a.quality_status='ACCEPTED' AND a.reuse_scope IN ('OWNER','PUBLIC') AND a.purpose IN ('BACKGROUND','CHARACTER','CHARACTER_VARIANT','EVENT')")
        suffix=(' AND '+' AND '.join(extra)) if extra else ''
        with self.repository.connection() as con:
            self.repository.scope(con,owner_scope,epoch=owner_epoch)
            rows=con.execute('''SELECT a.asset_id FROM media_assets a JOIN scopes s ON s.scope_id=a.owner_scope
                WHERE a.lifecycle='ACTIVE' AND s.status='ACTIVE' AND s.lifecycle_epoch=a.owner_epoch AND a.asset_id>?
                AND ((a.owner_scope=? AND a.owner_epoch=?) OR (a.visibility='PUBLIC' AND a.share_approved=1 AND a.reuse_scope='PUBLIC' AND a.quality_status='ACCEPTED'))
                '''+suffix+' ORDER BY a.asset_id LIMIT ?',[*parameters,limit+1]).fetchall()
        items=[]
        for row in rows[:limit]:
            try:
                if scene_projection:
                    with self.repository.connection() as con:
                        asset=con.execute('SELECT * FROM media_assets WHERE asset_id=?',(row['asset_id'],)).fetchone()
                        self.assets._authorized(con,asset,owner_scope,owner_epoch)
                        item=self.public(asset)
                        rules=item['scene_rules']
                        if not rules or len({c['character_id'] for c in rules['characters']})!=len(rules['characters']):continue
                        if asset['purpose']=='BACKGROUND' and rules['characters']:continue
                        if asset['purpose'] in ('CHARACTER','CHARACTER_VARIANT') and (len(rules['characters'])!=1 or not asset['transparent']):continue
                        item['own']=asset['owner_scope']==owner_scope
                        item['quality_status']='ACCEPTED'
                        items.append(item)
                else:items.append(self.info(row['asset_id'],owner_scope,owner_epoch))
            except RepositoryError:continue  # A concurrent revocation wins over an older list page.
        return {'assets':items,'next_after':rows[limit-1]['asset_id'] if len(rows)>limit else None}

    def content(self,asset_id,owner_scope,owner_epoch,*,expected_version=None):
        if expected_version is not None and expected_version<1:raise RepositoryError('INVALID_ASSET_VERSION',422)
        with self.repository.connection() as con:
            row=con.execute('SELECT * FROM media_assets WHERE asset_id=?',(asset_id,)).fetchone()
            self.assets._authorized(con,row,owner_scope,owner_epoch);row=dict(row)
            if expected_version is not None and row['version']!=expected_version:raise RepositoryError('ASSET_VERSION_CONFLICT')
        path=self.assets._path(row['file_path'])
        if not path.is_file() and self.recovery:
            self.recovery.restore_cache(asset_id,owner_scope,owner_epoch)
            return self.content(asset_id,owner_scope,owner_epoch,expected_version=expected_version)
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=row['sha256']:raise RepositoryError('ASSET_FILE_UNAVAILABLE',404)
        with self.repository.connection() as con:
            current=con.execute('SELECT * FROM media_assets WHERE asset_id=?',(asset_id,)).fetchone()
            self.assets._authorized(con,current,owner_scope,owner_epoch)
            if current['version']!=row['version']:raise RepositoryError('ASSET_VERSION_CONFLICT')
        return path
