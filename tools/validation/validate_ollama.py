"""Optional one-turn real Ollama trial, gated by current GPU availability."""
from pathlib import Path
import argparse,json,os,re,shutil,socket,subprocess,sys,time
import httpx

ROOT=Path(__file__).resolve().parents[2]
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--artifacts-dir',type=Path,default=ROOT/'.local/verification')
parser.add_argument('--label',default='ollama_trial')
args=parser.parse_args();audit=args.artifacts_dir.resolve();(audit/'logs').mkdir(parents=True,exist_ok=True);(audit/'manifests').mkdir(exist_ok=True)
assert args.label.replace('_','').replace('-','').isalnum()
result={'performed':False};samples=[]
exe=shutil.which('nvidia-smi')
for _ in range(3):
    if not exe:break
    p=subprocess.run([exe,'--query-gpu=utilization.gpu,memory.used,memory.total','--format=csv,noheader,nounits'],capture_output=True,text=True)
    if p.returncode:break
    samples.append([int(x.strip()) for x in p.stdout.strip().splitlines()[0].split(',')]);time.sleep(.5)
result['gpu_samples']=samples
with httpx.Client(base_url='http://127.0.0.1:11434',timeout=3,trust_env=False) as probe:
    try:
        tags=probe.get('/api/tags').json();models=probe.get('/api/ps').json().get('models',[])
        available=any(m.get('name')=='qwen3.5:9b' for m in tags.get('models',[]))
    except httpx.HTTPError:available=False;models=[]
if not samples or max(x[0] for x in samples)>10 or models or not available:
    result['reason']='GPU not confirmed idle (<=10%), another Ollama model active, or required installed model unavailable'
else:
    runtime=ROOT/'.local/validation-runtime'/args.label;assert not runtime.exists();runtime.mkdir(parents=True)
    record=audit/'logs'/(args.label+'.shutdown.json');stop=audit/'logs'/(args.label+'.stop');assert not record.exists() and not stop.exists()
    with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    env={k:v for k,v in os.environ.items() if not k.startswith(('DUOLINK_','AWS_','VITE_')) and k not in {'PYTHONPATH','PYTHONHOME','GOOGLE_APPLICATION_CREDENTIALS'}}
    env.update(PYTHONDONTWRITEBYTECODE='1',PYTHONIOENCODING='utf-8',AWS_EC2_METADATA_DISABLED='true',__PYVENV_LAUNCHER__=sys.executable)
    cmd=[sys._base_executable,str(ROOT/'tools/validation/run_validation_server.py'),'--runtime',str(runtime),'--port',str(port),'--record',str(record),'--stop',str(stop),'--auth','closed','--story','ollama']
    out=open(audit/'logs'/(args.label+'.uvicorn.txt'),'w',encoding='utf-8');process=subprocess.Popen(cmd,cwd=ROOT/'backend',env=env,stdout=out,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
    result.update(performed=True,port=port,pid=process.pid,model='qwen3.5:9b',turns=1)
    try:
        with httpx.Client(base_url=f'http://127.0.0.1:{port}',timeout=180,trust_env=False) as client:
            deadline=time.monotonic()+25
            while time.monotonic()<deadline:
                if process.poll() is not None:raise RuntimeError('Validation server exited before ready')
                try:
                    if client.get('/health',timeout=1).status_code==200:break
                except httpx.HTTPError:pass
                time.sleep(.1)
            else:raise RuntimeError('Validation server startup timeout')
            startup=json.loads(record.with_suffix('.startup.json').read_text())
            assert startup['processor']=='DirectorTurnProcessor' and startup['provider_type']=='OllamaProvider'
            assert startup['registry']=='WorkflowRegistry' and startup['generation_queue']=='GenerationQueue'
            game=client.post('/api/sessions',json={'world_id':'director_demo'});assert game.status_code==201
            state=game.json()['state'];auth={'Authorization':'Bearer '+game.json()['session_token']};path='/api/sessions/'+state['session_id']
            body={'request_id':'actual_ollama_1','expected_state_version':0,'message':'\uc548\ub155\ud558\uc138\uc694. \uc624\ub298\uc740 \ucc45 \uc774\uc57c\uae30\ub97c \ub098\ub204\uace0 \uc2f6\uc5b4\uc694.'}
            begin=time.perf_counter();turn=client.post(path+'/turns',headers=auth,json=body);result['turn_seconds']=round(time.perf_counter()-begin,3);result['status']=turn.status_code
            if turn.status_code!=200:
                result['response']=turn.json();raise AssertionError('Real Ollama turn did not commit')
            reply=turn.json();assert reply['state_version']==1 and [x['speaker'] for x in reply['messages']]==['PLAYER','CHARACTER']
            assert re.search('[\uac00-\ud7a3]',reply['messages'][1]['content'])
            saved=client.get(path,headers=auth).json();assert saved['state_version']==1
            assert client.post(path+'/turns',headers=auth,json=body).json()==reply
            assert client.get(path+'/messages',headers=auth).json()['messages']==reply['messages']
            result.update(verdict='PASS',response=reply,approved_state=saved,media_initialized=True,stored_and_replayed=True)
    except Exception as error:
        result.update(verdict='FAIL',error_type=type(error).__name__,error=str(error))
    finally:
        if process.poll() is None:
            stop.write_text('stop\n');process.wait(timeout=25)
        out.close();result['server_exit_code']=process.returncode
        if record.exists():result['shutdown']=json.loads(record.read_text())
        with socket.socket() as s:result['listener_closed']=s.connect_ex(('127.0.0.1',port))!=0
(audit/'manifests'/(args.label+'.json')).write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
print(json.dumps({k:v for k,v in result.items() if k not in ['response','approved_state','shutdown']},ensure_ascii=True))