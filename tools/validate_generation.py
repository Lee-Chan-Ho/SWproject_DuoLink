"""Explicit real ComfyUI integration run. Uses isolated fixture scopes/DB; never approves generated results."""
import argparse
import json
from pathlib import Path
import sys
import time
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from app.image_manager.repository import MediaRepository
from app.image_manager.compose import AssetStore,SceneComposer
from app.image_manager.generation_models import ComposeRequest,GenerationSpec
from app.image_manager.workflow_registry import WorkflowRegistry
from app.media_api.schemas import RegisterScope,SemanticScene,CompositionBody,CommitEvent
from app.workers.generation_store import GenerationQueue
from app.workers.generation import GenerationWorker
from app.workers.comfy_client import ComfyClient,ComfyError,ModelVerifier


class OffsetClock:
    offset=0
    def __call__(self): return time.time()+self.offset


class LossOnce:
    def __init__(self,client): self.client=client; self.submissions=0; self.lose_next=True
    def __getattr__(self,key): return getattr(self.client,key)
    def submit(self,payload):
        self.submissions+=1; result=self.client.submit(payload)
        if self.lose_next:
            self.lose_next=False
            raise ComfyError('INJECTED_LOST_RESPONSE_AFTER_REAL_ACCEPT')
        return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--models',type=Path,required=True); parser.add_argument('--output',type=Path,default=ROOT/'.local/generation-integration')
    parser.add_argument('--base-url',default='http://127.0.0.1:8188'); args=parser.parse_args()
    run_id=uuid4().hex; folder=args.output.resolve()/run_id; folder.mkdir(parents=True)
    report={'run_id':run_id,'mode':'REAL_COMFY_ISOLATED_FIXTURE','ui_changed':False,'real_b_auth_verified':False,
        'quality_auto_approved':False,'lease_expiry_injection_seconds':61,'cases':[],'status':'RUNNING'}
    def save(): (folder/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    save(); registry=WorkflowRegistry(); db=folder/'media.sqlite'; repository=MediaRepository(db)
    assets=AssetStore(repository,folder/'assets'); composer=SceneComposer(repository,registry,assets); clock=OffsetClock()
    queue=GenerationQueue(repository,clock=clock)
    raw=ComfyClient(args.base_url,verifier=ModelVerifier(args.models,ROOT/'experiments/model-lock.json',registry.model_lock_sha256))
    client=LossOnce(raw)
    snapshot=json.loads((ROOT/'contracts/fixtures/game-snapshot.json').read_text(encoding='utf-8'))
    def prepare(index):
        owner='validation_scope_'+str(index)
        repository.register_scope(RegisterScope(scope_id=owner,kind='SESSION',principal_id='validation_principal_'+str(index)))
        scene=SemanticScene.model_validate({**snapshot['scene'],'session_id':'validation_session_'+str(index),'generation_allowed':True})
        body={k:v for k,v in snapshot['composition'].items() if k not in ('context_id','composition_id','composition_revision')}
        body['session_id']=scene.session_id
        request=ComposeRequest(candidate_id='validation_candidate_'+str(index),owner_scope=owner,owner_epoch=1,
            scene=scene,body=CompositionBody.model_validate(body),generation=[GenerationSpec(element_id='background',purpose='BACKGROUND',
                workflow_id='zimage-scene',parameters={'seed':20261126+index,'prompt':'Photorealistic wide establishing photograph of a quiet modern Korean university courtyard, soft clear afternoon daylight, ivory stone academic buildings, green trees, a few benches, empty open central walkway, no people, no writing, no interface, no watermark.'})])
        prepared=composer.prepare(request); value=prepared['request']; candidate=prepared['prepared']
        event=CommitEvent(**{key:getattr(scene,key) for key in ('session_id','state_version','scene_id','scene_revision')},commit_event_id='validation_commit_'+str(index),
            context_id='validation_context_'+str(index),candidate_id=candidate.candidate_id,payload_hash=candidate.payload_hash,owner_scope=owner,owner_epoch=1,generation_intents=value.generation_intents)
        repository.receive_commit(event); jobs=queue.synchronize(context_id=event.context_id)
        if len(jobs)!=1: raise RuntimeError('EXPECTED_ONE_VALIDATION_JOB')
        return owner,event.context_id,jobs[0]
    def wait(worker,case):
        started=time.monotonic(); seen=[]
        while time.monotonic()-started<420:
            state=worker.tick()
            if not seen or state!=seen[-1]:
                seen.append(state); case['states']=seen; save(); print(json.dumps({'case':case['name'],'status':state}),flush=True)
            if state in ('REVIEW_PENDING','CANCELLED','FAILED','REJECTED'): return state
            time.sleep(1)
        raise RuntimeError('REAL_RUN_COMPLETION_UNCONFIRMED')
    try:
        # Real request accepted by Comfy; only its client response is fault-injected as lost.
        owner,context,job=prepare(1); case={'name':'lost_response_reopen_worker','job_id':job}; report['cases'].append(case)
        worker=GenerationWorker(queue,registry,assets,client); first=worker.tick(); case['initial_status']=first
        if first!='SUBMISSION_UNKNOWN': raise RuntimeError('EXPECTED_INJECTED_RESPONSE_LOSS')
        clock.offset=61
        reopened=MediaRepository(db); queue=GenerationQueue(reopened,clock=clock); assets=AssetStore(reopened,folder/'assets')
        worker=GenerationWorker(queue,registry,assets,client)
        if wait(worker,case)!='REVIEW_PENDING' or client.submissions!=1: raise RuntimeError('REOPEN_RECOVERY_FAILED')
        with reopened.connection() as connection:
            case['assets']=[dict(row) for row in connection.execute('SELECT asset_id,quality_status,visibility,reuse_scope,sha256,width,height,file_path FROM media_assets WHERE job_id=?',(job,))]
        if not case['assets'] or any(row['quality_status']!='REVIEW_PENDING' or row['visibility']!='PRIVATE' for row in case['assets']):
            raise RuntimeError('QUALITY_GATE_FAILED')
        # The old B fixture defaults still render until a separate quality decision.
        if reopened.get_head(context).elements[0].asset_id!='fixture_background': raise RuntimeError('UNREVIEWED_IMAGE_APPLIED')
        for index,mode in [(2,'cancel_after_submit'),(3,'scope_delete_after_submit')]:
            owner,context,job=prepare(index); case={'name':mode,'job_id':job}; report['cases'].append(case)
            worker=GenerationWorker(queue,registry,assets,client)
            if worker.tick()!='RUNNING': raise RuntimeError('EXPECTED_ACCEPTED_REAL_JOB')
            if index==2: queue.cancel(job,owner,1)
            else: repository.delete_scope(owner,'validation_delete_'+str(index))
            if wait(worker,case)!='CANCELLED': raise RuntimeError('LOGICAL_CANCEL_FAILED')
            with reopened.connection() as connection:
                case['registered_asset_count']=connection.execute('SELECT count(*) FROM media_assets WHERE job_id=?',(job,)).fetchone()[0]
                if case['registered_asset_count']!=0: raise RuntimeError('LATE_RESULT_REGISTERED')
        report.update(status='PASSED',real_submission_count=client.submissions,model_hashes=raw.model_evidence)
        save(); print(json.dumps({'result':str(folder/'result.json'),'status':report['status'],'submissions':client.submissions},ensure_ascii=False),flush=True)
    except Exception as error:
        report.update(status='FAILED',error=getattr(error,'code',str(error))); save(); raise
    finally: raw.close()


if __name__=='__main__': main()
