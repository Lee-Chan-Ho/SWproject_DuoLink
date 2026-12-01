import hashlib
import json
import httpx
import pytest

from app.workers.comfy_client import ComfyClient, ComfyError, ModelVerifier


def client(handler):
    return ComfyClient(verifier=None,client=httpx.Client(base_url='http://127.0.0.1:8188',transport=httpx.MockTransport(handler)))


def attempt(): return {'attempt_id':'a1','prompt_id':'550e8400-e29b-41d4-a716-446655440000','graph_hash':'f'*64}
def prompt(a): return [0,a['prompt_id'],{}, {'duolink_attempt_id':a['attempt_id'],'duolink_graph_sha256':a['graph_hash']}]


def test_lost_response_is_not_retried_by_http_client():
    requests=[]
    def handler(request): requests.append(request); raise httpx.ReadTimeout('response lost',request=request)
    transport=client(handler)
    with pytest.raises(ComfyError) as result: transport.submit({'prompt':{},'prompt_id':attempt()['prompt_id']})
    assert not result.value.rejected and len(requests)==1


def test_validation_rejection_is_definite_but_server_error_is_ambiguous():
    for status,definite in [(400,True),(422,True),(500,False)]:
        transport=client(lambda _:httpx.Response(status,json={'error':'error'}))
        with pytest.raises(ComfyError) as result: transport.submit({'prompt':{}})
        assert result.value.rejected==definite


def test_partial_failed_history_is_still_terminal_evidence():
    a=attempt(); history={'prompt':prompt(a),'status':{'completed':False,'status_str':'error'},'outputs':{}}
    transport=client(lambda _:httpx.Response(200,json={a['prompt_id']:history}))
    state,result=transport.lookup(a); assert state=='HISTORY' and result==history


def test_history_identity_conflict_is_not_treated_as_our_result():
    a=attempt(); wrong=prompt(a); wrong[3]['duolink_attempt_id']='other'
    transport=client(lambda _:httpx.Response(200,json={a['prompt_id']:{'prompt':wrong,'status':{'completed':True}}}))
    with pytest.raises(ComfyError,match='IDENTITY_CONFLICT'): transport.lookup(a)


def test_empty_history_and_queue_is_absent_not_permission_to_resubmit():
    paths=[]
    def handler(request):
        paths.append(request.url.path)
        return httpx.Response(200,json={'queue_running':[],'queue_pending':[]} if request.url.path=='/queue' else {})
    transport=client(handler); assert transport.lookup(attempt())==('ABSENT',None)
    assert all(path!='/prompt' for path in paths)


@pytest.mark.parametrize('descriptor',[
    {'filename':'../secret.png'}, {'filename':'a.png','subfolder':'../../'},
    {'filename':'a.png','subfolder':'C:/secret'}, {'filename':'a.png','type':'input'},
    {'filename':'a.png','subfolder':'%2e%2e'}, {'filename':'\\secret'},
])
def test_output_descriptor_cannot_read_arbitrary_paths(descriptor):
    transport=client(lambda _:pytest.fail('invalid output must not cause network I/O'))
    with pytest.raises(ComfyError,match='DESCRIPTOR'): transport.download(descriptor)


def test_model_file_and_lock_integrity_are_verified_and_rechecked_after_changes(tmp_path):
    folder=tmp_path/'models'; (folder/'vae').mkdir(parents=True); model=folder/'vae/ae.safetensors'; model.write_bytes(b'original')
    lock=tmp_path/'lock.json'; raw=json.dumps({'vae/ae.safetensors':{'bytes':8,'sha256':hashlib.sha256(b'original').hexdigest()}}).encode(); lock.write_bytes(raw)
    verifier=ModelVerifier(folder,lock,hashlib.sha256(raw).hexdigest()); graph={'1':{'class_type':'VAELoader','inputs':{'vae_name':'ae.safetensors'}}}
    assert verifier.verify(graph)['vae/ae.safetensors']==hashlib.sha256(b'original').hexdigest()
    model.write_bytes(b'changed!')
    with pytest.raises(ComfyError,match='HASH_MISMATCH'): verifier.verify(graph)
    with pytest.raises(ComfyError,match='LOCK_MISMATCH'): ModelVerifier(folder,lock,'0'*64)


def test_busy_gpu_defers_before_reading_models_or_submitting_work():
    paths=[]
    def handler(request): paths.append(request.url.path); return httpx.Response(200,json={'devices':[{'type':'cuda','vram_free':1024}]})
    transport=client(handler)
    with pytest.raises(ComfyError,match='GPU_MEMORY_BUSY'): transport.preflight({})
    assert paths==['/system_stats']


def test_windows_output_subfolder_is_normalized_without_allowing_escape():
    def handler(request):
        assert request.url.params['subfolder']=='duolink/jobs/job_safe'
        return httpx.Response(200,content=b'image')
    transport=client(handler)
    assert transport.download({'filename':'10_00001_.png','subfolder':r'duolink\jobs\job_safe','type':'output'})==b'image'
    for folder in (r'..\secret',r'C:\secret',r'\\host\share',r'\absolute'):
        with pytest.raises(ComfyError,match='DESCRIPTOR'):transport.download({'filename':'a.png','subfolder':folder})


@pytest.mark.parametrize('free,reserved,unused,accepted',[(3,4,.1,True),(1,1,.1,False),(3,4,3,False)])
def test_comfy_resident_allocations_count_once_but_external_memory_does_not(free,reserved,unused,accepted):
    gib=1024**3
    class Verifier:
        def verify(self,graph):return {}
    def handler(request):return httpx.Response(200,json={'devices':[{'type':'cuda','vram_total':8*gib,'vram_free':free*gib,'torch_vram_total':reserved*gib,'torch_vram_free':unused*gib}]} if request.url.path=='/system_stats' else {})
    transport=client(handler);transport.verifier=Verifier()
    if accepted:transport.preflight({})
    else:
        with pytest.raises(ComfyError,match='GPU_MEMORY_BUSY'):transport.preflight({})
