from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'backend'))
sys.path.insert(0, str(ROOT/'backend/tests_support'))
from pathlib import Path
import argparse,hashlib,json,os,socket,sqlite3,subprocess,time,sys
import httpx
from validation_support import (seed_asset,settings,snapshot,compose_body,INTERNAL,REVIEW,OWNER,OTHER,ADMIN)
from app.media_api.schemas import CompositionBody,PrepareRequest

BASE=ROOT
POC=ROOT
PYTHON=Path(sys.executable)
parser=argparse.ArgumentParser()
parser.add_argument('--label',default='http_run')
parser.add_argument('--artifacts-dir',type=Path,default=ROOT/'.local/verification')
args=parser.parse_args()
LABEL=args.label
AUDIT=args.artifacts_dir.resolve()
(AUDIT/'logs').mkdir(parents=True,exist_ok=True)
(AUDIT/'manifests').mkdir(parents=True,exist_ok=True)
assert LABEL.replace('_','').replace('-','').isalnum(), 'Use a simple local run label'
RUNTIME=POC/'.local/validation-runtime'/LABEL
assert not RUNTIME.exists(),'Never overwrite a previous HTTP run'
RUNTIME.mkdir(parents=True)
review=seed_asset(RUNTIME)
transcript=[];processes=[]
env={k:v for k,v in os.environ.items() if not k.startswith(('DUOLINK_','AWS_')) and k not in {'PYTHONPATH','PYTHONHOME','GOOGLE_APPLICATION_CREDENTIALS'}}
env.update(PYTHONIOENCODING='utf-8',PYTHONDONTWRITEBYTECODE='1',AWS_EC2_METADATA_DISABLED='true',__PYVENV_LAUNCHER__=str(PYTHON))
with socket.socket() as s:s.bind(('127.0.0.1',0));PORT=s.getsockname()[1]
URL=f'http://127.0.0.1:{PORT}'
client=httpx.Client(base_url=URL,timeout=180,trust_env=False)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()

def redact(value):
    if isinstance(value,dict):return {k:('[REDACTED]' if k.lower() in {'session_token','authorization','token'} else redact(v)) for k,v in value.items()}
    if isinstance(value,list):return [redact(x) for x in value]
    return value

def save():
    (AUDIT/'logs'/f'{LABEL}_transcript.json').write_text(json.dumps(transcript,indent=2,ensure_ascii=False),encoding='utf-8')

def req(method,path,expected,**kwargs):
    r=client.request(method,path,**kwargs)
    try:body=redact(r.json())
    except (ValueError,UnicodeError):body={'bytes':len(r.content),'sha256':hashlib.sha256(r.content).hexdigest()}
    transcript.append({'phase':phase,'method':method,'path':path,'request':redact(kwargs),'status':r.status_code,
        'headers':{k:v for k,v in r.headers.items() if k.lower() in ['cache-control','vary','access-control-allow-origin','access-control-allow-credentials']},'response':body})
    save()
    assert r.status_code==expected,(method,path,r.status_code,redact(body))
    return r

def start(name,auth='synthetic',story='deterministic',application='factory'):
    record=AUDIT/'logs'/f'{LABEL}_{name}.shutdown.json';stop=AUDIT/'logs'/f'{LABEL}_{name}.stop'
    assert not record.exists() and not stop.exists()
    log=open(AUDIT/'logs'/f'{LABEL}_{name}.uvicorn.txt','w',encoding='utf-8')
    cmd=[sys._base_executable,str(POC/'tools/validation/run_validation_server.py'),'--runtime',str(RUNTIME),'--port',str(PORT),
         '--record',str(record),'--stop',str(stop),'--auth',auth,'--story',story,'--application',application]
    p=subprocess.Popen(cmd,cwd=POC/'backend',env=env,stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
    item={'name':name,'process':p,'log':log,'stop':stop,'record':record,'pid':p.pid,'command':cmd}
    processes.append(item)
    deadline=time.monotonic()+25
    while time.monotonic()<deadline:
        if p.poll() is not None:raise RuntimeError(f'PoC server failed: {p.returncode}; inspect {name} log')
        try:
            if client.get('/api/health',timeout=1).status_code==200:break
        except httpx.HTTPError:pass
        time.sleep(0.1)
    else:raise RuntimeError('PoC startup timeout')
    command=f"$stageListeners=@(Get-NetTCPConnection -State Listen -LocalPort {PORT} | Select-Object OwningProcess,LocalAddress,LocalPort); $stageChildren=@(Get-CimInstance Win32_Process -Filter 'ParentProcessId = {p.pid}' | Select-Object ProcessId,Name); @{{listeners=$stageListeners;children=$stageChildren}} | ConvertTo-Json -Depth 4 -Compress"
    proof=json.loads(subprocess.check_output(['powershell','-NoProfile','-Command',command],text=True,encoding='utf-8'))
    assert len(proof['listeners'])==1 and proof['listeners'][0]['OwningProcess']==p.pid and proof['listeners'][0]['LocalAddress']=='127.0.0.1',proof
    assert all(c['Name'].lower()=='conhost.exe' for c in proof['children']),proof
    item['listener_proof']=proof
    return item

def stop(item):
    p=item['process']
    if p.poll() is None:
        item['stop'].write_text('stop\n')
        try:p.wait(timeout=25)
        except subprocess.TimeoutExpired:
            p.terminate();p.wait(timeout=10);raise RuntimeError('Graceful stop failed; only owned PoC PID terminated')
    item['log'].close()
    assert p.returncode==0,(item['name'],p.returncode)
    data=json.loads(item['record'].read_text())
    assert data['owned_state_cleared'] and not data['ready_after_stop'] and data['events'][-3:]==['media:exited','game:exited','root:closed']
    item['shutdown']=data
    with socket.socket() as s:assert s.connect_ex(('127.0.0.1',PORT))!=0

try:
    phase='closed-auth'
    one=start('closed',auth='closed')
    req('GET','/api/health',200);req('GET','/health',200)
    r=req('GET','/api/auth/session',503,headers={'Authorization':'Bearer forged','X-Role':'ADMIN'})
    assert r.json()['code']=='SESSION_AUTH_NOT_CONFIGURED'
    stop(one)
    phase='synthetic-auth'
    two=start('synthetic')
    req('GET','/api/health',200);req('GET','/health',200)
    schema=req('GET','/openapi.json',200).json()
    methods={(m.upper(),path) for path,values in schema['paths'].items() for m in values}
    media_methods={(m,p) for m,p in methods if not p.startswith('/api/sessions') and p!='/api/health' and not p.startswith('/api/voice/')}
    legacy={tuple(item) for item in json.loads((ROOT/'backend/tests_support/api_baseline.json').read_text())}
    assert {item for item in methods if not item[1].startswith('/api/voice/')}==legacy
    assert len(methods)==39 and len(media_methods)==26
    # Every media operation is reachable at its unchanged path and stays closed
    # without credentials. No GPU or mutation can be triggered by these probes.
    for method,path in sorted(media_methods):
        actual=path.replace('{asset_id}',review['asset_id']).replace('{context_id}','seed_context').replace('{job_id}','unknown_job')
        req(method,actual,200 if path=='/health' else 401,**({'json':{}} if method=='POST' else {}))
    for headers,expected,code in [({},401,'UNAUTHORIZED'),({'Authorization':'Bearer wrong'},401,'UNAUTHORIZED'),({**INTERNAL,'Origin':'http://localhost:5173'},403,'INTERNAL_BROWSER_REQUEST_FORBIDDEN')]:
        r=req('POST','/api/internal/media/scopes',expected,headers=headers,json={'scope_id':'scope_a','kind':'SESSION','principal_id':'principal_a'})
        assert r.json()['code']==code
    media_hash_before_game=sha(RUNTIME/'media.sqlite3')
    game=req('POST','/api/sessions',201,json={'world_id':'director_demo'}).json()
    path='/api/sessions/'+game['state']['session_id'];auth={'Authorization':'Bearer '+game['session_token']}
    assert req('GET',path,401).json()['detail']['code']=='AUTH_REQUIRED'
    assert req('GET',path,404,headers=OWNER).json()['detail']['code']=='SESSION_NOT_FOUND'
    assert req('GET',path,200,headers=auth).json()==game['state']
    first_body={'request_id':'http_turn_1','expected_state_version':0,'message':'\uc548\ub155\ud558\uc138\uc694.'}
    first=req('POST',path+'/turns',200,headers=auth,json=first_body).json()
    assert first['state_version']==1 and [m['speaker'] for m in first['messages']]==['PLAYER','CHARACTER']
    assert all(m['message_id'] and m['content'] for m in first['messages'])
    assert req('POST',path+'/turns',200,headers=auth,json=first_body).json()==first
    assert req('POST',path+'/turns',409,headers=auth,json={**first_body,'message':'changed'}).json()['detail']['code']=='REQUEST_CONFLICT'
    assert req('POST',path+'/turns',409,headers=auth,json={**first_body,'request_id':'stale'}).json()['detail']['code']=='STATE_CONFLICT'
    second_body={'request_id':'http_turn_2','expected_state_version':1,'message':'\uc624\ub298\uc740 \ucc45\uc744 \uc77d\uace0 \uc2f6\uc5b4\uc694.'}
    second=req('POST',path+'/turns',200,headers=auth,json=second_body).json()
    saved_state=req('GET',path,200,headers=auth).json()
    assert saved_state['state_version']==2 and saved_state['scene']['location_id']==game['state']['scene']['location_id']
    assert saved_state['story']['ending_id'] is None
    page=req('GET',path+'/messages?limit=2',200,headers=auth).json()
    older=req('GET',path+'/messages',200,headers=auth,params={'limit':2,'before_id':page['next_before_id']}).json()
    assert len(page['messages'])==len(older['messages'])==2
    assert older['messages']==first['messages'] and page['messages']==second['messages']
    all_log=req('GET',path+'/messages',200,headers=auth).json()
    assert len(all_log['messages'])==4
    assert req('POST','/api/sessions',422,json={'world_id':19}).json()['detail']['code']=='VALIDATION_ERROR'
    assert sha(RUNTIME/'media.sqlite3')==media_hash_before_game,'Game requests modified media DB'
    game_hash_before_media=sha(RUNTIME/'game.sqlite3')
    for scope,principal in [('scope_a','principal_a'),('scope_b','principal_b')]:
        req('POST','/api/internal/media/scopes',201,headers=INTERNAL,json=dict(scope_id=scope,kind='SESSION',principal_id=principal))
    invalid=req('POST','/api/internal/media/scopes',422,headers=INTERNAL,json={'secret_input':'never_echo_this'})
    assert invalid.json()['code']=='INVALID_REQUEST' and 'never_echo_this' not in invalid.text and 'detail' not in invalid.json()
    fixture=snapshot()
    body={k:v for k,v in fixture['composition'].items() if k not in ('context_id','composition_id','composition_revision')}
    body['session_id']='plain_session'
    prepared=PrepareRequest(candidate_id='plain_candidate',owner_scope='scope_a',owner_epoch=1,body=CompositionBody.model_validate(body),generation_intents=[])
    candidate=req('POST','/api/internal/media/candidates',201,headers=INTERNAL,json=prepared.model_dump()).json()
    event={**{k:getattr(prepared.body,k) for k in ('session_id','state_version','scene_id','scene_revision')},
        'commit_event_id':'plain_event','context_id':'plain_context','candidate_id':prepared.candidate_id,
        'payload_hash':candidate['payload_hash'],'owner_scope':'scope_a','owner_epoch':1,'generation_intents':[]}
    committed=req('POST','/api/internal/media/commits',200,headers=INTERNAL,json=event).json()
    assert committed['status']=='APPLIED' and req('POST','/api/internal/media/commits',200,headers=INTERNAL,json=event).json()==committed
    req('GET','/api/internal/media/contexts/plain_context/head',200,headers=INTERNAL)
    composed=req('POST','/api/internal/media/compose',201,headers=INTERNAL,json=compose_body(fixture)).json()
    event={**{k:fixture['scene'][k] for k in ('session_id','state_version','scene_id','scene_revision')},
        'commit_event_id':'http_compose_event','context_id':'http_context','candidate_id':composed['prepared']['candidate_id'],
        'payload_hash':composed['prepared']['payload_hash'],'owner_scope':'scope_a','owner_epoch':1,
        'generation_intents':composed['request']['generation_intents']}
    req('POST','/api/internal/media/commits',200,headers=INTERNAL,json=event)
    saved_head=req('GET','/api/internal/media/contexts/http_context/head',200,headers=INTERNAL).json()
    job=saved_head['pending_job_ids'][0];query={'owner_scope':'scope_a','owner_epoch':1}
    assert req('GET','/api/internal/media/jobs/'+job,200,headers=INTERNAL,params=query).json()['status']=='QUEUED'
    cancelled=req('POST','/api/internal/media/jobs/'+job+'/cancel',200,headers=INTERNAL,json=query).json()
    assert cancelled['status']=='CANCELLED'
    saved_head=req('GET','/api/internal/media/contexts/http_context/head',200,headers=INTERNAL).json()
    assert job not in saved_head['pending_job_ids']
    bad=compose_body(fixture);bad['generation'][0]['parameters']['nodes']={'arbitrary':'forbidden'}
    assert req('POST','/api/internal/media/compose',422,headers=INTERNAL,json=bad).json()['code']=='GENERATION_CONFIGURATION_INVALID'
    req('GET','/api/internal/media/reviews/pending',200,headers=REVIEW)
    accepted=req('POST','/api/internal/media/reviews',200,headers=REVIEW,json=review).json()
    assert accepted['quality_status']=='ACCEPTED' and accepted['visibility']=='PRIVATE'
    assert req('POST','/api/internal/media/reviews',200,headers=REVIEW,json=review).json()==accepted
    asset='/api/assets/'+review['asset_id']
    owner_info=req('GET',asset,200,headers=OWNER).json()
    asset_bytes=req('GET',asset+'/content',200,headers=OWNER).content
    assert asset_bytes.startswith(b'\x89PNG')
    assert req('GET',asset,404,headers=OTHER).json()['code']=='ASSET_NOT_FOUND'
    req('GET',asset+'/content',404,headers=OTHER)
    assert req('GET','/api/admin/media/assets',403,headers={**OWNER,'X-Role':'ADMIN'}).json()['code']=='CAPABILITY_REQUIRED'
    req('GET','/api/admin/media/assets',200,headers=ADMIN)
    req('GET','/api/admin/media/assets/'+review['asset_id']+'/content',200,headers=ADMIN)
    req('GET','/api/admin/media/audit',200,headers=ADMIN)
    req('GET','/api/media-review/pending',403,headers=OWNER)
    req('GET','/api/media-review/pending',200,headers=ADMIN)
    assert req('POST','/api/media-review/decisions',403,headers=ADMIN,json=review).json()['code']=='REVIEW_ORIGIN_FORBIDDEN'
    assert req('GET','/api/auth/session',200,headers=OWNER).json()['uid']=='principal_a'
    req('GET','/api/internal/media/assets',200,headers=INTERNAL,params=query)
    req('GET','/api/internal/media/assets/'+review['asset_id'],200,headers=INTERNAL,params=query)
    req('GET','/api/internal/media/assets/'+review['asset_id']+'/content',200,headers=INTERNAL,params=query)
    for route,origin,expected,allowed in [('/api/sessions','http://localhost:5173',200,True),('/api/sessions','https://untrusted.invalid',400,False),('/api/auth/session','http://localhost:5173',405,False),('/api/internal/media/scopes','http://localhost:5173',405,False)]:
        r=req('OPTIONS',route,expected,headers={'Origin':origin,'Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'authorization,content-type'})
        assert (r.headers.get('access-control-allow-origin')==origin)==allowed
        assert 'access-control-allow-credentials' not in r.headers
    r=req('GET',path,200,headers={**auth,'Origin':'http://localhost:5173'})
    assert r.headers['cache-control']=='no-store' and r.headers['access-control-allow-origin']=='http://localhost:5173'
    r=req('GET',asset,200,headers={**OWNER,'Origin':'http://localhost:5173'})
    assert r.headers['cache-control']=='private, no-store' and 'access-control-allow-origin' not in r.headers
    assert {'cookie','authorization'} <= {s.strip().lower() for s in r.headers['vary'].split(',')}
    assert sha(RUNTIME/'game.sqlite3')==game_hash_before_media,'Media requests modified game DB'
    stop(two)
    phase='restart'
    three=start('restart')
    assert req('GET',path,200,headers=auth).json()==saved_state
    assert req('GET',path+'/messages',200,headers=auth).json()==all_log
    assert req('POST',path+'/turns',200,headers=auth,json=first_body).json()==first
    assert req('GET','/api/internal/media/contexts/http_context/head',200,headers=INTERNAL).json()==saved_head
    assert req('GET','/api/internal/media/jobs/'+job,200,headers=INTERNAL,params=query).json()['status']=='CANCELLED'
    assert req('GET',asset,200,headers=OWNER).json()==owner_info
    assert req('GET',asset+'/content',200,headers=OWNER).content==asset_bytes
    stop(three)
    assert three['shutdown']['provider_calls']==0,'Saved replay unexpectedly called model'
    tables={}
    for name in ['game.sqlite3','media.sqlite3']:
        with sqlite3.connect(RUNTIME/name) as con:
            tables[name]=[r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
            con.execute('BEGIN EXCLUSIVE');con.rollback()
            if name=='media.sqlite3':assert con.execute('PRAGMA journal_mode').fetchone()[0]=='delete'
    assert 'game_sessions' in tables['game.sqlite3'] and 'scopes' not in tables['game.sqlite3']
    assert 'scopes' in tables['media.sqlite3'] and 'game_sessions' not in tables['media.sqlite3']
    original_request_count=len(transcript)
    assert original_request_count==94
    phase='product-default'
    default=start('product_default',auth='closed',story='mock',application='product')
    req('GET','/api/health',200);req('GET','/health',200)
    default_schema=req('GET','/openapi.json',200).json()
    default_operations={(m.upper(),p) for p,v in default_schema['paths'].items() for m in v}
    assert {item for item in default_operations if not item[1].startswith('/api/voice/')}==legacy
    assert len(default_operations)==39
    assert req('GET','/api/auth/session',503).json()['code']=='SESSION_AUTH_NOT_CONFIGURED'
    req('GET','/api/assets',503)
    assert req('POST','/api/internal/media/scopes',503,json={}).json()['code']=='INTERNAL_AUTH_NOT_CONFIGURED'
    demo=req('POST','/api/sessions',201,json={'world_id':'director_demo'}).json()
    dpath='/api/sessions/'+demo['state']['session_id'];dauth={'Authorization':'Bearer '+demo['session_token']}
    req('GET',dpath,401);req('GET',dpath,200,headers=dauth)
    assert req('POST',dpath+'/turns',200,headers=dauth,json={'request_id':'product_default_turn','expected_state_version':0,'message':'hello'}).json()['state_version']==1
    assert len(req('GET',dpath+'/messages',200,headers=dauth).json()['messages'])==2
    stop(default)
    assert json.loads(default['record'].with_suffix('.startup.json').read_text())['processor']=='MockTurnProcessor'
    result={'verdict':'PASS','port':PORT,'http_requests':len(transcript),'r2_semantic_requests':original_request_count,'product_default_requests':len(transcript)-original_request_count,'operations':len(methods),'game_operations':5,'media_operations':26,'voice_operations':8,'legacy_operations':31,
        'all_media_paths_unauthenticated_closed':True,'root_app_without_mounts':True,'separate_databases':True,'cross_database_writes':False,
        'restart_restored_state_log_head_asset_and_cancelled_job':True,'tables':tables,'processes':[{k:v for k,v in p.items() if k not in ['process','log','stop','record']} for p in processes]}
    (AUDIT/'manifests'/f'{LABEL}.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({'verdict':'PASS','http_requests':len(transcript),'port':PORT,'pids':[p['pid'] for p in processes],'all_shutdowns_graceful':True}),flush=True)
finally:
    for p in processes:
        if p['process'].poll() is None:stop(p)
    client.close();save()