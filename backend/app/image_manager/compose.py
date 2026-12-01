"""Internal scene preparation and private reusable asset projection. No browser auth claims."""
from __future__ import annotations
import hashlib
import io
import json
import struct
from pathlib import Path
from uuid import uuid4

from PIL import Image
from app.image_manager.repository import MediaRepository, RepositoryError, canonical, digest
from app.image_manager.generation_models import ComposeRequest
from app.image_manager.workflow_registry import WorkflowRegistry, ResolvedReference
from app.image_manager.file_guard import locked_assets
from app.media_api.schemas import GenerationIntent, PrepareRequest, SceneComposition, SemanticScene


def semantic_key(scene: SemanticScene, purpose: str, element_id: str) -> dict:
    value=scene.model_dump(exclude={'session_id','state_version','scene_id','scene_revision','generation_allowed'})
    if purpose=='BACKGROUND': value['characters']=[]
    if purpose in ('CHARACTER','CHARACTER_VARIANT'):
        character=next((item for item in scene.characters if item.character_id==element_id),None)
        if character is None: raise RepositoryError('CHARACTER_TARGET_NOT_IN_SCENE',422)
        value['characters']=[character.model_dump()]
    return value


class AssetStore:
    def __init__(self, repository: MediaRepository, directory: Path):
        self.repository=repository; self.directory=Path(directory).resolve(); self.directory.mkdir(parents=True,exist_ok=True)

    def _path(self, relative: str):
        path=(self.directory/relative).resolve()
        if not path.is_relative_to(self.directory): raise RepositoryError('ASSET_PATH_INVALID')
        return path

    def _authorized(self, connection, asset, owner_scope, owner_epoch, *, accepted=True):
        self.repository.scope(connection,owner_scope,epoch=owner_epoch)
        if asset is None or asset['lifecycle']!='ACTIVE': raise RepositoryError('ASSET_NOT_FOUND',404)
        self.repository.scope(connection,asset['owner_scope'],epoch=asset['owner_epoch'])
        own=asset['owner_scope']==owner_scope and asset['owner_epoch']==owner_epoch
        public=(asset['visibility']=='PUBLIC' and asset['share_approved'] and asset['reuse_scope']=='PUBLIC' and asset['quality_status']=='ACCEPTED')
        if not own and not public: raise RepositoryError('ASSET_NOT_FOUND',404)
        if accepted and (asset['quality_status']!='ACCEPTED' or asset['reuse_scope'] not in ('OWNER','PUBLIC')):
            raise RepositoryError('ASSET_NOT_REUSABLE')

    def resolve(self, connection, asset_id, owner_scope, owner_epoch):
        asset=connection.execute('SELECT * FROM media_assets WHERE asset_id=?',(asset_id,)).fetchone()
        self._authorized(connection,asset,owner_scope,owner_epoch)
        return ResolvedReference(asset_id,asset['sha256'],owner_scope,owner_epoch,True,True),dict(asset)

    def find(self, plan, owner_scope, owner_epoch, designated):
        with self.repository.connection() as connection:
            return self._find_metadata(connection,plan,owner_scope,owner_epoch,designated)

    def _find_metadata(self, connection, plan, owner_scope, owner_epoch, designated):
        rows=connection.execute('''SELECT * FROM media_assets WHERE purpose=? AND style_id=? AND lifecycle='ACTIVE'
            AND quality_status='ACCEPTED' AND (asset_id=? OR intent_hash=?)
            ORDER BY CASE WHEN asset_id=? THEN 0 ELSE 1 END,version DESC,asset_id''',
            (plan['purpose'],plan['style_id'],designated,plan['intent_hash'],designated)).fetchall()
        for row in rows:
            if row['semantic_json']!=canonical(plan['semantic']): continue
            try: self._authorized(connection,row,owner_scope,owner_epoch)
            except RepositoryError: continue
            path=self._path(row['file_path'])
            # A disappeared/corrupt cache is ineligible, even when its metadata is still present.
            if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest()==row['sha256']: return dict(row)
        return None

    @locked_assets
    def register_outputs(self, queue, job_id, token, outputs):
        """Files already decoded into attempt-specific paths. Registration rechecks every fence."""
        with self.repository.transaction() as connection:
            row=queue.joined(connection,job_id); queue._valid(connection,row,token)
            plan=json.loads(row['plan_json'])
            for role, ref in plan['references'].items():
                _, asset=self.resolve(connection,ref['asset_id'],row['owner_scope'],row['owner_epoch'])
                if asset['version']!=ref['version'] or asset['sha256']!=ref['sha256']: raise RepositoryError('REFERENCE_VERSION_CHANGED')
            ids=[]
            for output in outputs:
                old=connection.execute('SELECT asset_id,sha256 FROM media_assets WHERE job_id=? AND output_node=?',(job_id,output['output_node'])).fetchone()
                if old:
                    if old['sha256']!=output['sha256']: raise RepositoryError('OUTPUT_CONTENT_CONFLICT')
                    ids.append(old['asset_id']); continue
                asset_id='asset_'+uuid4().hex
                connection.execute('''INSERT INTO media_assets(asset_id,owner_scope,owner_epoch,job_id,output_node,purpose,intent_hash,
                    semantic_json,style_id,file_path,sha256,bytes,width,height,mode,transparent)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(asset_id,row['owner_scope'],row['owner_epoch'],job_id,output['output_node'],
                    plan['purpose'],plan['intent_hash'],canonical(plan['semantic']),plan['style_id'],output['file_path'],output['sha256'],output['bytes'],
                    output['width'],output['height'],output['mode'],int(output['transparent'])))
                ids.append(asset_id)
            connection.execute("UPDATE generation_jobs SET status='REVIEW_PENDING',last_error=NULL WHERE job_id=?",(job_id,))
            connection.execute("UPDATE generation_intents SET status='REVIEW_PENDING' WHERE job_id=?",(job_id,))
            connection.execute("UPDATE generation_attempts SET status='REVIEW_PENDING' WHERE attempt_id=?",(row['attempt_id'],))
            queue._release(connection,job_id)
            return ids

    @locked_assets
    def write_output(self, attempt_id, node_id, data: bytes, *, require_alpha=False, expected_size=None):
        if not attempt_id.isalnum() or not node_id.isalnum(): raise RepositoryError('OUTPUT_ID_INVALID')
        if not 0<len(data)<=32*1024*1024: raise RepositoryError('IMAGE_BYTES_LIMIT',422)
        if len(data)<24 or not data.startswith(b'\x89PNG\r\n\x1a\n'): raise RepositoryError('IMAGE_FORMAT_OR_SIZE',422)
        width,height=struct.unpack('>II',data[16:24])
        if min(width,height)<1 or width*height>8_294_400: raise RepositoryError('IMAGE_FORMAT_OR_SIZE',422)
        with Image.open(io.BytesIO(data)) as picture:
            if picture.format!='PNG' or picture.width*picture.height>8_294_400: raise RepositoryError('IMAGE_FORMAT_OR_SIZE',422)
            if expected_size and picture.size!=tuple(expected_size): raise RepositoryError('IMAGE_DIMENSIONS_MISMATCH',422)
            picture.load()
            extrema=picture.getchannel('A').getextrema() if 'A' in picture.getbands() else None
            transparent=bool(extrema and extrema[0]==0 and extrema[1]>0)
            if require_alpha and not transparent: raise RepositoryError('CHARACTER_ALPHA_REQUIRED',422)
            metrics=dict(width=picture.width,height=picture.height,mode=picture.mode,transparent=transparent)
        relative=f'attempts/{attempt_id}/{node_id}.png'; path=self._path(relative); path.parent.mkdir(parents=True,exist_ok=True)
        # Same attempt/node is immutable. A different stale worker cannot overwrite current output.
        if path.exists():
            if path.read_bytes()!=data: raise RepositoryError('OUTPUT_CONTENT_CONFLICT')
        else:
            with path.open('xb') as stream: stream.write(data)
        return {**metrics,'output_node':node_id,'file_path':relative,'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)}

    def apply_accepted(self, job_id, asset_id, expected_asset_version):
        with self.repository.connection() as connection:
            from app.workers.generation_store import GenerationQueue
            caller=GenerationQueue.joined(connection,job_id)
            prior=connection.execute('SELECT * FROM media_assets WHERE asset_id=?',(asset_id,)).fetchone()
            self._authorized(connection,prior,caller['owner_scope'],caller['owner_epoch'])
            prior=dict(prior)
        path=self._path(prior['file_path'])
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=prior['sha256']: raise RepositoryError('ASSET_FILE_MISSING_OR_CHANGED')
        with self.repository.transaction() as connection:
            from app.workers.generation_store import GenerationQueue
            job=GenerationQueue.joined(connection,job_id)
            self.repository.scope(connection,job['owner_scope'],epoch=job['owner_epoch'])
            if job['intent_status']=='CANCELLED' or job['expected_cancel_version']!=job['cancel_version']: raise RepositoryError('JOB_CANCELLED')
            asset=connection.execute('SELECT * FROM media_assets WHERE asset_id=?',(asset_id,)).fetchone()
            self._authorized(connection,asset,job['owner_scope'],job['owner_epoch'])
            if asset['version']!=expected_asset_version or asset['version']!=prior['version'] or asset['sha256']!=prior['sha256']: raise RepositoryError('ASSET_VERSION_CONFLICT')
            plan=json.loads(job['plan_json'])
            if asset['purpose']!=plan['purpose'] or asset['style_id']!=plan['style_id'] or asset['semantic_json']!=canonical(plan['semantic']) or asset['intent_hash']!=job['intent_hash']:
                raise RepositoryError('ASSET_SCENE_MISMATCH')
            head=self.repository._head(connection,job['context_id'],job['owner_epoch']); value=head.model_dump()
            if head.render_mode=='FULL_CG':
                if job['element_id']!='full_cg' or plan['purpose']!='EVENT': raise RepositoryError('PATCH_MODE_CONFLICT')
                target=head.full_cg_asset_id
                if target!=asset_id and target!=plan['expected_asset_id']: raise RepositoryError('ELEMENT_INTENT_CONFLICT')
                value['full_cg_asset_id']=asset_id
            else:
                target=next((e for e in head.elements if e.element_id==job['element_id']),None)
                if target is None or target.intent_hash!=job['intent_hash'] or (target.asset_id!=asset_id and target.asset_id!=plan['expected_asset_id']):
                    raise RepositoryError('ELEMENT_INTENT_CONFLICT')
                for element in value['elements']:
                    if element['element_id']==job['element_id']: element['asset_id']=asset_id
            value['pending_job_ids']=[ident for ident in head.pending_job_ids if ident!=job_id]
            if value==head.model_dump() and job['status']=='READY': return head
            value.update(composition_id='cmp_'+uuid4().hex,composition_revision=head.composition_revision+1)
            updated=SceneComposition.model_validate(value)
            connection.execute('INSERT INTO compositions VALUES(?,?,?,?)',(job['context_id'],updated.composition_revision,updated.composition_id,updated.model_dump_json()))
            connection.execute('UPDATE heads SET revision=? WHERE context_id=? AND revision=?',(updated.composition_revision,job['context_id'],head.composition_revision))
            connection.execute("UPDATE generation_jobs SET status='READY' WHERE job_id=?",(job_id,))
            connection.execute("UPDATE generation_intents SET status='READY' WHERE job_id=?",(job_id,))
            return updated

    def invalidate_presentations(self, connection, asset_id, *, unauthorized_only=False):
        """A block/quality rejection revokes old heads too, without changing B's game-state pointer."""
        heads=connection.execute('''SELECT c.body_json,x.context_id,x.candidate_id,x.owner_scope,x.owner_epoch FROM heads h
            JOIN compositions c ON c.context_id=h.context_id AND c.revision=h.revision
            JOIN contexts x ON x.context_id=h.context_id WHERE instr(c.body_json,?)>0''',('"'+asset_id+'"',)).fetchall()
        for row in heads:
            try: head=self.repository._head(connection,row['context_id'])
            except RepositoryError: continue
            if unauthorized_only:
                current=connection.execute('SELECT * FROM media_assets WHERE asset_id=?',(asset_id,)).fetchone()
                try: self._authorized(connection,current,row['owner_scope'],row['owner_epoch'])
                except RepositoryError: pass
                else: continue
            def eligible_fallback(value):
                if not value or value==asset_id: return None
                item=connection.execute('SELECT * FROM media_assets WHERE asset_id=?',(value,)).fetchone()
                if item is None: return value  # B's original default/fixture reference.
                try: self._authorized(connection,item,row['owner_scope'],row['owner_epoch'])
                except RepositoryError: return None
                return value
            value=head.model_dump(); changed=False
            candidate=connection.execute('SELECT request_json FROM candidates WHERE candidate_id=?',(row['candidate_id'],)).fetchone()
            original=PrepareRequest.model_validate_json(candidate['request_json']).body
            if head.render_mode=='FULL_CG' and head.full_cg_asset_id==asset_id:
                fallback=eligible_fallback(original.full_cg_asset_id)
                value['full_cg_asset_id']=fallback or 'fallback_full_cg'; changed=True
            else:
                for item in value['elements']:
                    if item['asset_id']!=asset_id: continue
                    source=next((e for e in original.elements if e.element_id==item['element_id']),None)
                    fallback=eligible_fallback(source.asset_id if source else None)
                    value_id='fallback_'+hashlib.sha256(item['element_id'].encode()).hexdigest()[:20]
                    item['asset_id']=fallback or value_id; changed=True
            if not changed: continue
            value.update(fallback_used=True,composition_id='cmp_'+uuid4().hex,composition_revision=head.composition_revision+1)
            updated=SceneComposition.model_validate(value)
            connection.execute('INSERT INTO compositions VALUES(?,?,?,?)',(row['context_id'],updated.composition_revision,updated.composition_id,updated.model_dump_json()))
            connection.execute('UPDATE heads SET revision=? WHERE context_id=?',(updated.composition_revision,row['context_id']))


class SceneComposer:
    def __init__(self, repository, registry: WorkflowRegistry, assets: AssetStore):
        self.repository,self.registry,self.assets=repository,registry,assets

    def prepare(self, request: ComposeRequest):
        value=request.body.model_dump(); plans={}; intents=[]; observed=[]
        with self.repository.connection() as connection:
            self.repository.scope(connection,request.owner_scope,epoch=request.owner_epoch)
            for spec in request.generation:
                if request.body.render_mode=='FULL_CG':
                    if spec.element_id!='full_cg' or spec.purpose!='EVENT': raise RepositoryError('GENERATION_TARGET_MISMATCH',422)
                    expected=request.body.full_cg_asset_id
                else:
                    target=next((e for e in request.body.elements if e.element_id==spec.element_id),None)
                    if target is None or (spec.purpose=='BACKGROUND' and target.layer!='BACKGROUND') or (spec.purpose in ('CHARACTER','CHARACTER_VARIANT') and target.layer!='CHARACTER'):
                        raise RepositoryError('GENERATION_TARGET_MISMATCH',422)
                    expected=target.asset_id
                references={}; grants={}
                for role,asset_id in spec.references.items():
                    grant,asset=self.assets.resolve(connection,asset_id,request.owner_scope,request.owner_epoch)
                    references[role]={'asset_id':asset_id,'version':asset['version'],'sha256':asset['sha256']}; grants[role]=grant; observed.append(asset)
                built=self.registry.build(spec.workflow_id,spec.workflow_version,spec.purpose,job_id='prepare',access_scope=request.owner_scope,
                    access_epoch=request.owner_epoch,parameters=spec.parameters,references=grants)
                identity={'purpose':spec.purpose,'workflow_id':spec.workflow_id,'workflow_version':spec.workflow_version,
                    'template_sha256':built.template_sha256,'parameters':spec.parameters,'references':references,
                    'style_id':spec.style_id,'semantic':semantic_key(request.scene,spec.purpose,spec.element_id)}
                plan={**identity,'intent_hash':digest(identity),'expected_asset_id':expected}
                match=self.assets.find(plan,request.owner_scope,request.owner_epoch,expected)
                if match:
                    observed.append(match)
                    if request.body.render_mode=='FULL_CG': value['full_cg_asset_id']=match['asset_id']
                    else:
                        for element in value['elements']:
                            if element['element_id']==spec.element_id: element['asset_id']=match['asset_id']
                    continue
                value['fallback_used']=True
                if not request.scene.generation_allowed: continue
                plans[spec.element_id]=plan
                intents.append(GenerationIntent(target_element_id=spec.element_id,intent_hash=plan['intent_hash'],purpose=spec.purpose,
                    workflow_id=spec.workflow_id,workflow_version=spec.workflow_version))
                for element in value['elements']:
                    if element['element_id']==spec.element_id: element['intent_hash']=plan['intent_hash']
        # Preparation and immutable plan registration are one transaction; no external I/O here.
        prepared=PrepareRequest(candidate_id=request.candidate_id,owner_scope=request.owner_scope,owner_epoch=request.owner_epoch,
            body=value,generation_intents=intents)
        with self.repository.transaction() as connection:
            candidate=self.repository.prepare(prepared,connection)
            self.repository.scope(connection,request.owner_scope,epoch=request.owner_epoch)
            for previous in observed:
                current=connection.execute('SELECT * FROM media_assets WHERE asset_id=?',(previous['asset_id'],)).fetchone()
                self.assets._authorized(connection,current,request.owner_scope,request.owner_epoch)
                if current['version']!=previous['version'] or current['sha256']!=previous['sha256']: raise RepositoryError('ASSET_VERSION_CONFLICT')
            signature=digest({'scene':request.scene.model_dump(),'plans':plans})
            old=connection.execute('SELECT plans_hash FROM candidate_plans WHERE candidate_id=?',(request.candidate_id,)).fetchone()
            if old and old['plans_hash']!=signature: raise RepositoryError('CANDIDATE_PLAN_CONFLICT')
            connection.execute('INSERT OR IGNORE INTO candidate_plans VALUES(?,?,?,?)',(request.candidate_id,request.scene.model_dump_json(),canonical(plans),signature))
        return {'prepared':candidate,'request':prepared}
