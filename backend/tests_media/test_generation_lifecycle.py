import io
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import pytest
from PIL import Image

from app.image_manager.compose import AssetStore, SceneComposer
from app.image_manager.generation_models import ComposeRequest, GenerationSpec
from app.image_manager.repository import MediaRepository, RepositoryError
from app.image_manager.workflow_registry import WorkflowRegistry
from app.media_api.schemas import CommitEvent, CompositionBody, RegisterScope, SemanticScene
from app.workers.generation_store import GenerationQueue
from app.workers.generation import GenerationWorker
from app.workers.comfy_client import ComfyError


def png(size=(1024,576), *, alpha=False):
    image=Image.new('RGBA' if alpha else 'RGB',size,(100,170,120,200) if alpha else (100,170,120))
    if alpha: image.putpixel((0,0),(0,0,0,0))
    stream=io.BytesIO(); image.save(stream,format='PNG'); return stream.getvalue()


class Clock:
    now=1000.
    def __call__(self): return self.now


class FakeComfy:
    def __init__(self):
        self.submissions=[]; self.ready=True; self.delivered_timeout=False; self.busy=False; self.result_error=False
        self.before_submit=None; self.data=png(); self.download_count=0
    def queue(self): return {'queue_running':[[0,'foreign']] if self.busy else [],'queue_pending':[]}
    def preflight(self, graph): pass
    def upload(self, reference, data): pass
    def submit(self, payload):
        self.submissions.append(payload)
        if self.before_submit: self.before_submit()
        if self.delivered_timeout: raise ComfyError('COMFY_CONNECTION_UNKNOWN')
        return {'prompt_id':payload['prompt_id']}
    def lookup(self, attempt):
        if not self.ready: return 'ABSENT',None
        payload=next((p for p in self.submissions if p['prompt_id']==attempt['prompt_id']),None)
        if payload is None: return 'ABSENT',None
        node='15' if '15' in payload['prompt'] else '10'
        return 'HISTORY',{'status':{'completed':not self.result_error,'status_str':'error' if self.result_error else 'success'},
            'outputs':{node:{'images':[{'filename':'result.png','subfolder':'duolink','type':'output'}]}}}
    def download(self,image): self.download_count+=1; return self.data


@pytest.fixture
def runtime(repository,tmp_path,snapshot):
    clock=Clock(); registry=WorkflowRegistry(); assets=AssetStore(repository,tmp_path/'assets')
    queue=GenerationQueue(repository,clock=clock); composer=SceneComposer(repository,registry,assets); client=FakeComfy()
    def prepare(state=0, *, allowed=True, targets=('BACKGROUND',), candidate=None):
        scene=SemanticScene.model_validate({**snapshot['scene'],'state_version':state,'generation_allowed':allowed})
        body={k:v for k,v in snapshot['composition'].items() if k not in ('context_id','composition_id','composition_revision')}
        body['state_version']=state
        specs=[GenerationSpec(element_id='background' if purpose=='BACKGROUND' else 'character_main',purpose=purpose,
            workflow_id='zimage-scene' if purpose=='BACKGROUND' else 'zimage-character',parameters={'prompt':'A quiet sunlit university campus courtyard, no people.'}) for purpose in targets]
        request=ComposeRequest(candidate_id=candidate or f'candidate_gen_{state}',owner_scope='scope_a',owner_epoch=1,
            scene=scene,body=CompositionBody.model_validate(body),generation=specs)
        return composer.prepare(request)
    def commit(prepared,state=0):
        request=prepared['request']; candidate=prepared['prepared']
        event=CommitEvent(**{key:getattr(request.body,key) for key in ('session_id','state_version','scene_id','scene_revision')},
            commit_event_id=f'event_gen_{state}',context_id=f'ctx_gen_{state}',candidate_id=candidate.candidate_id,payload_hash=candidate.payload_hash,
            owner_scope='scope_a',owner_epoch=1,generation_intents=request.generation_intents)
        repository.receive_commit(event); queue.synchronize(context_id=event.context_id)
        return [row['job_id'] for row in jobs() if row['context_id']==event.context_id]
    def jobs():
        with repository.connection() as con:
            return [dict(row) for row in con.execute('SELECT j.*,i.context_id FROM generation_jobs j JOIN generation_intents i ON i.job_id=j.job_id')]
    def worker(): return GenerationWorker(queue,registry,assets,client)
    return dict(repository=repository,clock=clock,registry=registry,assets=assets,queue=queue,client=client,prepare=prepare,commit=commit,jobs=jobs,worker=worker,composer=composer)


def test_prepared_uncommitted_never_runs_and_duplicate_commit_enrollment_is_idempotent(runtime):
    r=runtime; prepared=r['prepare'](); assert r['queue'].synchronize()==[]; assert r['worker']().tick()=='IDLE'
    ids=r['commit'](prepared); assert len(ids)==1; assert r['queue'].synchronize()==[]
    assert ids[0] in r['repository'].get_head('ctx_gen_0').pending_job_ids


def test_success_is_private_review_pending_not_automatically_presented(runtime):
    r=runtime; job=r['commit'](r['prepare']())[0]; worker=r['worker']()
    assert worker.tick()=='RUNNING'; assert worker.tick()=='REVIEW_PENDING'
    with r['repository'].connection() as con:
        asset=con.execute('SELECT * FROM media_assets WHERE job_id=?',(job,)).fetchone()
        assert (asset['quality_status'],asset['visibility'],asset['reuse_scope'])==('REVIEW_PENDING','PRIVATE','NONE')
        asset_id=asset['asset_id']
    assert r['repository'].get_head('ctx_gen_0').elements[0].asset_id=='fixture_background'
    with pytest.raises(RepositoryError,match='NOT_REUSABLE'): r['assets'].apply_accepted(job,asset_id,1)


def test_lost_submit_response_recovers_same_prompt_without_resubmission(runtime):
    r=runtime; job=r['commit'](r['prepare']())[0]; r['client'].delivered_timeout=True; worker=r['worker']()
    assert worker.tick()=='SUBMISSION_UNKNOWN'; assert worker.tick()=='REVIEW_PENDING'
    assert len(r['client'].submissions)==1; assert r['queue'].get(job)['attempt_id']


def test_crash_after_arming_but_before_post_remains_unknown_and_blocks_next_gpu_claim(runtime):
    r=runtime; ids=r['commit'](r['prepare'](targets=('BACKGROUND','CHARACTER')))
    job=r['queue'].claim('crashing_worker'); plan=json.loads(job['plan_json'])
    built=r['registry'].build(plan['workflow_id'],'v1',plan['purpose'],job_id=job['job_id'],access_scope='scope_a',access_epoch=1,parameters=plan['parameters'])
    r['queue'].begin_attempt(job['job_id'],job['lease_token'],{'prompt':built.prompt},built.graph_sha256)
    r['queue'].arm_submission(job['job_id'],job['lease_token']); r['clock'].now+=61
    recovered=r['worker'](); assert recovered.tick()=='SUBMISSION_UNKNOWN'
    assert r['client'].submissions==[]; assert r['worker']().tick()=='IDLE'
    assert len(ids)==2


def test_restart_after_accepted_submission_recovers_terminal_result(runtime):
    r=runtime; job=r['commit'](r['prepare']())[0]; assert r['worker']().tick()=='RUNNING'; r['clock'].now+=61
    reopened=MediaRepository(r['repository'].path); queue=GenerationQueue(reopened,clock=r['clock'])
    worker=GenerationWorker(queue,r['registry'],AssetStore(reopened,r['assets'].directory),r['client'])
    assert worker.tick()=='REVIEW_PENDING'; assert len(r['client'].submissions)==1


def test_single_gpu_lease_is_atomic_between_workers(runtime):
    r=runtime; r['commit'](r['prepare'](targets=('BACKGROUND','CHARACTER')))
    with ThreadPoolExecutor(2) as pool: results=list(pool.map(r['queue'].claim,['one','two']))
    assert sum(row is not None for row in results)==1


def test_queue_limits_count_after_duplicate_merge_and_rollback_new_enrollment(runtime):
    r=runtime; r['commit'](r['prepare'](targets=('BACKGROUND','CHARACTER')))
    assert r['queue'].synchronize()==[]
    with pytest.raises(RepositoryError,match='QUEUE_FULL'): r['commit'](r['prepare'](state=1),state=1)
    assert len(r['jobs']())==2


def test_generation_disabled_does_not_enqueue_even_with_missing_asset(runtime):
    r=runtime; request=r['prepare'](allowed=False); assert request['request'].generation_intents==[]
    assert r['commit'](request)==[]; assert r['worker']().tick()=='IDLE'


@pytest.mark.parametrize('delete_scope',[False,True])
def test_cancel_or_scope_deletion_after_submit_rejects_result_and_preserves_remote_compute_fence(runtime,delete_scope):
    r=runtime; job=r['commit'](r['prepare']())[0]; r['client'].ready=False; worker=r['worker'](); worker.tick()
    if delete_scope: r['repository'].delete_scope('scope_a','delete_scope_1')
    else: r['queue'].cancel(job,'scope_a',1)
    assert r['worker']().tick()=='IDLE'
    r['client'].ready=True; assert worker.tick()=='CANCELLED'; assert r['client'].download_count==0
    with r['repository'].connection() as con:
        assert con.execute('SELECT count(*) FROM media_assets').fetchone()[0]==0
        assert con.execute('SELECT job_id FROM gpu_slot').fetchone()[0] is None


def test_deleted_before_submission_cannot_start_gpu(runtime):
    r=runtime; r['commit'](r['prepare']()); r['repository'].delete_scope('scope_a','delete_pre')
    assert r['worker']().tick()=='IDLE'; assert r['client'].submissions==[]


def test_deadline_retains_slot_until_remote_completion_is_confirmed(runtime):
    r=runtime; job=r['commit'](r['prepare']())[0]; r['client'].ready=False; worker=r['worker'](); worker.tick()
    r['clock'].now+=301
    # Reacquire expired lease for reconciliation rather than retrying POST.
    worker=r['worker'](); assert worker.tick()=='TIMED_OUT'; assert r['worker']().tick()=='IDLE'
    r['client'].ready=True; assert worker.tick()=='TIMED_OUT'
    assert len(r['client'].submissions)==1; assert r['client'].download_count==0
    with r['repository'].connection() as con: assert con.execute('SELECT job_id FROM gpu_slot').fetchone()[0] is None


def test_busy_external_queue_defers_without_attempt_or_global_interrupt(runtime):
    r=runtime; job=r['commit'](r['prepare']())[0]; r['client'].busy=True
    assert r['worker']().tick()=='EXTERNAL_GPU_BUSY'; assert r['queue'].attempt(job) is None; assert r['client'].submissions==[]


def test_invalid_image_and_failed_execution_do_not_register_assets(runtime):
    r=runtime; r['commit'](r['prepare']()); r['client'].data=b'not an image'; worker=r['worker']()
    worker.tick(); assert worker.tick()=='FAILED'
    with r['repository'].connection() as con: assert con.execute('SELECT count(*) FROM media_assets').fetchone()[0]==0


def accept_fixture(r,job):
    # Test-only simulation of the future authenticated review transaction. No production auto-approval API.
    with r['repository'].transaction() as con:
        con.execute("UPDATE media_assets SET quality_status='ACCEPTED',reuse_scope='OWNER',version=version+1 WHERE job_id=?",(job,))
        return dict(con.execute('SELECT * FROM media_assets WHERE job_id=?',(job,)).fetchone())


def test_accepted_reuse_skips_new_generation_but_unreviewed_results_do_not(runtime):
    r=runtime; job=r['commit'](r['prepare']())[0]; worker=r['worker'](); worker.tick(); worker.tick()
    assert len(r['prepare'](state=1)['request'].generation_intents)==1
    asset=accept_fixture(r,job); reused=r['prepare'](state=2)
    assert reused['request'].generation_intents==[]; assert reused['request'].body.elements[0].asset_id==asset['asset_id']
    assert len(r['client'].submissions)==1


def test_independent_approved_results_merge_in_original_context_without_touching_new_turn(runtime):
    r=runtime; ids=r['commit'](r['prepare'](targets=('BACKGROUND','CHARACTER'))); worker=r['worker']()
    # Claim ordering is deterministic by generated IDs within equal timestamp. Use plan purpose per job.
    for _ in range(2):
        claimed=r['queue'].claim('manual')
        worker.current=claimed
        plan=json.loads(claimed['plan_json']); r['client'].data=png((832,1216),alpha=True) if plan['purpose']=='CHARACTER' else png()
        worker.tick(); worker.tick()
    r['commit'](r['prepare'](state=1,allowed=False),state=1)
    old=r['repository'].get_head('ctx_gen_0'); new=r['repository'].get_head('ctx_gen_1')
    for job in ids:
        asset=accept_fixture(r,job); r['assets'].apply_accepted(job,asset['asset_id'],asset['version'])
        same=r['assets'].apply_accepted(job,asset['asset_id'],asset['version'])
        assert same==r['repository'].get_head('ctx_gen_0')
    head=r['repository'].get_head('ctx_gen_0'); assert head.composition_revision==old.composition_revision+2
    assert all(e.asset_id.startswith('asset_') for e in head.elements)
    assert r['repository'].get_head('ctx_gen_1')==new


def test_expired_worker_cannot_register_after_another_worker_takes_lease(runtime):
    r=runtime; job=r['commit'](r['prepare']())[0]; first=r['worker'](); first.tick(); old=first.current
    r['clock'].now+=61; claimed=r['queue'].claim('new_worker'); assert claimed['job_id']==job
    output=r['assets'].write_output(old['attempt_id'] or r['queue'].attempt(job)['attempt_id'],'10',png())
    with pytest.raises(RepositoryError,match='LEASE_LOST'):
        r['assets'].register_outputs(r['queue'],job,old['lease_token'],[output])
    with r['repository'].connection() as con: assert con.execute('SELECT count(*) FROM media_assets').fetchone()[0]==0


def test_expired_unsubmitted_claim_is_requeued_without_duplicate_attempt(runtime):
    r=runtime; job=r['commit'](r['prepare']())[0]; first=r['queue'].claim('crashed_before_prepare')
    r['clock'].now+=61; next_job=r['queue'].claim('recovered'); assert next_job['job_id']==job
    assert next_job['lease_token']!=first['lease_token']; assert r['queue'].attempt(job) is None


def test_partial_admission_of_multi_element_context_does_not_starve_remaining_jobs(runtime):
    r=runtime; r['queue'].global_limit=1
    ids=r['commit'](r['prepare'](targets=('BACKGROUND','CHARACTER'))); assert len(ids)==1
    worker=r['worker'](); worker.tick(); worker.tick()
    assert len(r['queue'].synchronize())==1; assert len(r['jobs']())==2


def test_execution_error_with_completed_false_releases_gpu_without_output(runtime):
    r=runtime; job=r['commit'](r['prepare']())[0]; r['client'].result_error=True
    worker=r['worker'](); worker.tick(); assert worker.tick()=='FAILED'
    assert r['client'].download_count==0
    with r['repository'].connection() as con: assert con.execute('SELECT job_id FROM gpu_slot').fetchone()[0] is None


def test_quality_approved_but_missing_cache_is_not_reused(runtime):
    r=runtime; job=r['commit'](r['prepare']())[0]; worker=r['worker'](); worker.tick(); worker.tick()
    asset=accept_fixture(r,job)
    # A missing cache is simulated by relocating this one test-owned file, never by deleting shared data.
    path=r['assets']._path(asset['file_path']); path.rename(path.with_suffix('.missing'))
    assert r['prepare'](state=1)['request'].generation_intents


def test_reference_revocation_during_compute_rejects_result_registration(runtime):
    r=runtime; background=r['commit'](r['prepare']())[0]; worker=r['worker'](); worker.tick(); worker.tick()
    source=accept_fixture(r,background)
    snapshot=r['repository'].get_head('ctx_gen_0'); scene=SemanticScene(session_id=snapshot.session_id,state_version=1,
        scene_id=snapshot.scene_id,scene_revision=snapshot.scene_revision,location_id='campus_courtyard',time_of_day='afternoon',
        characters=[],event_id=None,ending_id=None,generation_allowed=True)
    body={k:v for k,v in snapshot.model_dump().items() if k not in ('context_id','composition_id','composition_revision')}; body['state_version']=1
    request=ComposeRequest(candidate_id='reference_candidate',owner_scope='scope_a',owner_epoch=1,scene=scene,body=body,
        generation=[GenerationSpec(element_id='background',purpose='POSTPROCESS',workflow_id='birefnet-rgba',references={'reference':source['asset_id']})])
    prepared=r['composer'].prepare(request); jobs=r['commit'](prepared,state=1)
    worker=r['worker'](); worker.tick()
    with r['repository'].transaction() as con: con.execute("UPDATE media_assets SET lifecycle='BLOCKED',version=version+1 WHERE asset_id=?",(source['asset_id'],))
    # No result is published if a reference is revoked while Comfy keeps computing.
    r['client'].data=png(alpha=True); assert worker.tick()=='FAILED'
    with r['repository'].connection() as con: assert con.execute('SELECT count(*) FROM media_assets WHERE job_id=?',(jobs[0],)).fetchone()[0]==0


def test_restart_during_preparing_waits_for_external_queue_without_arming_post(runtime):
    r=runtime; job_id=r['commit'](r['prepare']())[0]; job=r['queue'].claim('old')
    plan=json.loads(job['plan_json']); graph=r['registry'].build(plan['workflow_id'],'v1',plan['purpose'],job_id=job_id,
        access_scope='scope_a',access_epoch=1,parameters=plan['parameters'])
    attempt=r['queue'].begin_attempt(job_id,job['lease_token'],{'prompt':graph.prompt},graph.graph_sha256)
    r['clock'].now+=61; r['client'].busy=True; worker=r['worker']()
    assert worker.tick()=='EXTERNAL_GPU_BUSY'; assert r['client'].submissions==[]
    assert r['queue'].attempt(job_id)['status']=='PREPARING'
    r['client'].busy=False; assert worker.tick()=='RUNNING'; assert worker.tick()=='REVIEW_PENDING'
    assert r['queue'].attempt(job_id)['attempt_id']==attempt['attempt_id']; assert len(r['client'].submissions)==1


def test_preparing_deadline_is_terminal_without_remote_submission(runtime):
    r=runtime; job_id=r['commit'](r['prepare']())[0]; job=r['queue'].claim('old')
    r['queue'].begin_attempt(job_id,job['lease_token'],{'prompt':{}},'0'*64)
    r['clock'].now+=301; assert r['worker']().tick()=='TIMED_OUT'; assert r['client'].submissions==[]
    with r['repository'].connection() as con: assert con.execute('SELECT job_id FROM gpu_slot').fetchone()[0] is None


def test_low_disk_space_fails_before_remote_submission(runtime,monkeypatch):
    from types import SimpleNamespace
    r=runtime; job=r['commit'](r['prepare']())[0]
    monkeypatch.setattr('app.workers.generation.shutil.disk_usage',lambda _:SimpleNamespace(free=0))
    assert r['worker']().tick()=='FAILED'; assert r['client'].submissions==[]
    assert r['queue'].get(job)['last_error']=='LOCAL_STORAGE_LOW'
