"""One durable GPU job per media DB. No global Comfy interrupt and no blind POST retry."""
from __future__ import annotations
import argparse
import json
import os
import shutil
from pathlib import Path
import threading
import time
from uuid import uuid4

from app.image_manager.compose import AssetStore
from app.image_manager.repository import MediaRepository, RepositoryError
from app.image_manager.workflow_registry import WorkflowRegistry, WorkflowError
from app.workers.comfy_client import ComfyClient, ComfyError, ModelVerifier
from app.workers.generation_store import GenerationQueue

OUTPUT_NODE={'zimage-scene':'10','zimage-character':'15','zimage-variant':'15','birefnet-rgba':'15','layer-composite':'10'}


class LeaseGuard:
    def __init__(self, queue, job, *, interval=15):
        self.queue,self.job,self.interval=queue,job,interval; self.stop=threading.Event()
    def __enter__(self):
        def beat():
            while not self.stop.wait(self.interval):
                try: self.queue.heartbeat(self.job['job_id'],self.job['lease_token'])
                except RepositoryError: return
        self.thread=threading.Thread(target=beat,daemon=True); self.thread.start(); return self
    def __exit__(self,*_): self.stop.set(); self.thread.join(timeout=1)


class GenerationWorker:
    def __init__(self, queue: GenerationQueue, registry: WorkflowRegistry, assets: AssetStore, client, *, worker_id=None):
        self.queue,self.registry,self.assets,self.client=queue,registry,assets,client
        self.worker_id=worker_id or 'worker_'+uuid4().hex; self.current=None

    def _references(self, job, plan):
        resolved={}; rows={}
        with self.queue.repository.connection() as connection:
            self.queue.repository.scope(connection,job['owner_scope'],epoch=job['owner_epoch'])
            for role,ref in plan['references'].items():
                grant,asset=self.assets.resolve(connection,ref['asset_id'],job['owner_scope'],job['owner_epoch'])
                if ref['version']!=asset['version'] or ref['sha256']!=asset['sha256']: raise RepositoryError('REFERENCE_VERSION_CHANGED')
                resolved[role]=grant; rows[role]=asset
        return resolved,rows

    def _submit_prepared(self, job, attempt, plan, references, rows):
        token=job['lease_token']; job_id=job['job_id']
        for role,grant in references.items(): self.client.upload(grant,self.assets._path(rows[role]['file_path']).read_bytes())
        # Upload took place outside SQL. Revalidate current grants and lease immediately before arming POST.
        self._references(job,plan)
        self.queue.arm_submission(job_id,token)
        try:
            self.client.submit(json.loads(attempt['payload_json']))
            self.queue.mark(job_id,token,'RUNNING')
        except ComfyError as error:
            self.queue.mark(job_id,token,'REJECTED' if error.rejected else 'SUBMISSION_UNKNOWN',error.code,terminal=error.rejected)

    def tick(self):
        if self.current is None: self.current=self.queue.claim(self.worker_id)
        if not self.current: return 'IDLE'
        job=self.current; job_id=job['job_id']; token=job['lease_token']
        try:
            job=self.queue.heartbeat(job_id,token); self.current=job
            with LeaseGuard(self.queue,job):
                attempt=self.queue.attempt(job_id); plan=json.loads(job['plan_json'])
                if job['intent_status']=='CANCELLED' and (not attempt or attempt['status']=='PREPARING'):
                    self.queue.mark(job_id,token,'CANCELLED',terminal=True); return 'CANCELLED'
                if attempt is None:
                    if shutil.disk_usage(self.assets.directory).free<512*1024*1024: raise RepositoryError('LOCAL_STORAGE_LOW',507)
                    remote=self.client.queue()
                    if remote.get('queue_running') or remote.get('queue_pending'):
                        self.queue.defer(job_id,token,'EXTERNAL_GPU_BUSY'); return 'EXTERNAL_GPU_BUSY'
                    references,rows=self._references(job,plan)
                    built=self.registry.build(plan['workflow_id'],plan['workflow_version'],plan['purpose'],job_id=job_id,
                        access_scope=job['owner_scope'],access_epoch=job['owner_epoch'],parameters=plan['parameters'],references=references)
                    if built.template_sha256!=plan['template_sha256']: raise WorkflowError('TEMPLATE_VERSION_CHANGED')
                    self.client.preflight(built.prompt)
                    attempt=self.queue.begin_attempt(job_id,token,{'prompt':built.prompt},built.graph_sha256)
                    self._submit_prepared(job,attempt,plan,references,rows)
                elif attempt['status']=='PREPARING':
                    if job['deadline'] is not None and self.queue.clock()>job['deadline']:
                        self.queue.mark(job_id,token,'TIMED_OUT','PREPARATION_DEADLINE_EXCEEDED',terminal=True); return 'TIMED_OUT'
                    remote=self.client.queue()
                    if remote.get('queue_running') or remote.get('queue_pending'):
                        self.queue.hold_preparing(job_id,token,'EXTERNAL_GPU_BUSY'); return 'EXTERNAL_GPU_BUSY'
                    references,rows=self._references(job,plan)
                    self.client.preflight(json.loads(attempt['payload_json'])['prompt'])
                    self._submit_prepared(job,attempt,plan,references,rows)
                else:
                    state,history=self.client.lookup(attempt)
                    expired=job['deadline'] is not None and self.queue.clock()>job['deadline']
                    if state=='HISTORY':
                        if job['intent_status']=='CANCELLED': self.queue.mark(job_id,token,'CANCELLED',terminal=True,history=history)
                        elif expired: self.queue.mark(job_id,token,'TIMED_OUT','DEADLINE_EXCEEDED',terminal=True,history=history)
                        elif history.get('status',{}).get('status_str')!='success': self.queue.mark(job_id,token,'FAILED','COMFY_EXECUTION_FAILED',terminal=True,history=history)
                        else: self._collect(job,attempt,plan,history)
                    elif expired: self.queue.mark(job_id,token,'TIMED_OUT','REMOTE_COMPLETION_UNCONFIRMED')
                    elif state=='ABSENT': self.queue.mark(job_id,token,'SUBMISSION_UNKNOWN','NO_REMOTE_EVIDENCE')
                    else: self.queue.mark(job_id,token,'RUNNING')
        except (ComfyError,WorkflowError,RepositoryError,OSError,ValueError) as error:
            code=getattr(error,'code',str(error) if isinstance(error,WorkflowError) else type(error).__name__)
            try:
                attempt=self.queue.attempt(job_id)
                if attempt is None:
                    if isinstance(error,ComfyError) and not error.rejected: self.queue.defer(job_id,token,code)
                    else: self.queue.mark(job_id,token,'FAILED',code,terminal=True)
                elif attempt['status']=='PREPARING':
                    if isinstance(error,ComfyError) and not error.rejected: self.queue.hold_preparing(job_id,token,code)
                    else: self.queue.mark(job_id,token,'FAILED',code,terminal=True)
                elif code=='ASSET_MAINTENANCE_BUSY':
                    self.queue.mark(job_id,token,'RECONCILING',code)
                elif attempt['history_json']:
                    self.queue.mark(job_id,token,'FAILED',code,terminal=True)
                else: self.queue.mark(job_id,token,'RECONCILING',code)
            except RepositoryError: self.current=None
        finally:
            with self.queue.repository.connection() as connection:
                row=self.queue.joined(connection,job_id)
                if row['lease_token']!=token: self.current=None
        with self.queue.repository.connection() as connection: return self.queue.joined(connection,job_id)['status']

    def _collect(self, job, attempt, plan, history):
        token=job['lease_token']; job_id=job['job_id']
        # Persist terminal evidence before filesystem I/O so a restart can safely repeat collection.
        self.queue.mark(job_id,token,'POSTPROCESSING',history=history)
        graph=json.loads(attempt['payload_json'])['prompt']; node=OUTPUT_NODE[plan['workflow_id']]
        images=history.get('outputs',{}).get(node,{}).get('images',[])
        if len(images)!=1: raise RepositoryError('EXPECTED_ONE_FINAL_IMAGE',422)
        data=self.client.download(images[0])
        dimensions=None
        if '6' in graph and graph['6']['class_type']=='EmptySD3LatentImage': dimensions=(graph['6']['inputs']['width'],graph['6']['inputs']['height'])
        elif plan['workflow_id']=='birefnet-rgba':
            _,rows=self._references(job,plan); dimensions=(rows['reference']['width'],rows['reference']['height'])
        elif plan['workflow_id']=='layer-composite':
            _,rows=self._references(job,plan); dimensions=(rows['background']['width'],rows['background']['height'])
        output=self.assets.write_output(attempt['attempt_id'],node,data,require_alpha=plan['purpose'] in ('CHARACTER','CHARACTER_VARIANT') or plan['workflow_id']=='birefnet-rgba',expected_size=dimensions)
        self.assets.register_outputs(self.queue,job_id,token,[output])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',type=Path,required=True); parser.add_argument('--assets',type=Path,required=True)
    parser.add_argument('--models',type=Path,required=True); parser.add_argument('--base-url',default='http://127.0.0.1:8188')
    parser.add_argument('--once',action='store_true'); arguments=parser.parse_args()
    repository=MediaRepository(arguments.database); registry=WorkflowRegistry(); assets=AssetStore(repository,arguments.assets)
    client=ComfyClient(arguments.base_url,verifier=ModelVerifier(arguments.models,registry.root/'experiments/model-lock.json',registry.model_lock_sha256))
    queue=GenerationQueue(repository); worker=GenerationWorker(queue,registry,assets,client)
    try:
        while True:
            try: queue.synchronize()
            except RepositoryError as error:
                if error.code!='GENERATION_QUEUE_FULL': raise
            result=worker.tick()
            print(json.dumps({'worker_id':worker.worker_id,'status':result}),flush=True)
            if arguments.once: break
            time.sleep(1)
    except KeyboardInterrupt: pass
    finally: client.close()


if __name__=='__main__': main()
