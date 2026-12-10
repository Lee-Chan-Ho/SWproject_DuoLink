"""Real loopback HTTP and optional Edge component UI for synthetic media/voice fixtures."""
from pathlib import Path
import argparse,os,sys,subprocess,socket,time,json,base64,hashlib
import httpx
ROOT=Path(__file__).resolve().parents[2]
from run_role_a_update_server import fixture_wav


def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--artifacts-dir',type=Path,required=True);p.add_argument('--label',required=True);p.add_argument('--node',type=Path,required=True);p.add_argument('--browser',action='store_true');a=p.parse_args();assert a.label.replace('_','').replace('-','').isalnum()
 audit=a.artifacts_dir.resolve();audit.mkdir(parents=True,exist_ok=True);runtime=ROOT/'.local/validation-runtime'/a.label;assert not runtime.exists();runtime.mkdir(parents=True)
 env={k:v for k,v in os.environ.items() if not k.startswith(('DUOLINK_','VITE_','AWS_')) and k not in ['PYTHONPATH','PYTHONHOME','GOOGLE_APPLICATION_CREDENTIALS','NODE_PATH','NODE_OPTIONS']};env.update(PYTHONDONTWRITEBYTECODE='1',PYTHONIOENCODING='utf-8',AWS_EC2_METADATA_DISABLED='true',__PYVENV_LAUNCHER__=sys.executable);env['PATH']=str(a.node.parent)+os.pathsep+env.get('PATH','')
 with socket.socket() as free:free.bind(('127.0.0.1',0));port=free.getsockname()[1]
 base=f'http://127.0.0.1:{port}';client=httpx.Client(base_url=base,timeout=30,trust_env=False);transcript=[];processes=[];phase='';browser_result=None
 def auth(role='owner',origin=True):return {'Authorization':'Bearer fixture-'+role,**({'Origin':base} if origin else {})}
 def req(method,path,expected,**kw):
  response=client.request(method,path,**kw);record=dict(phase=phase,method=method,path=path,status=response.status_code)
  try:record['code']=response.json().get('code')
  except (ValueError,AttributeError):record['bytes']=len(response.content)
  transcript.append(record);(audit/(a.label+'_http.json')).write_text(json.dumps(transcript,indent=2),encoding='utf-8');assert response.status_code in ([expected] if isinstance(expected,int) else expected),(method,path,response.status_code,expected)
  return response
 def start(mode):
  record=audit/(a.label+'_'+mode+'.shutdown.json');stop=audit/(a.label+'_'+mode+'.stop');assert not record.exists() and not stop.exists();log=open(audit/(a.label+'_'+mode+'.uvicorn.txt'),'w',encoding='utf-8')
  child=subprocess.Popen([sys._base_executable,str(ROOT/'tools/validation/run_role_a_update_server.py'),'--runtime',str(runtime/mode),'--port',str(port),'--record',str(record),'--stop',str(stop),'--voice',mode],cwd=ROOT/'backend',env=env,stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
  item=dict(child=child,record=record,stop=stop,log=log);processes.append(item)
  for i in range(200):
   if child.poll() is not None:raise RuntimeError('Owned fixture server startup failed')
   try:
    startup=record.with_suffix('.startup.json')
    if startup.exists() and client.get('/api/health').status_code==200:break
   except httpx.HTTPError:pass
   time.sleep(.1)
  else:raise RuntimeError('Fixture startup timeout')
  item['startup']=json.loads(startup.read_text());assert len(item['startup']['operations'])==39;return item
 def stop(item):
  if item['child'].poll() is None:item['stop'].write_text('stop');item['child'].wait(timeout=25)
  item['log'].close();assert item['child'].returncode==0;result=json.loads(item['record'].read_text());assert result['voice_state_cleared'] and result['events'][-1]=='root:closed';item['shutdown']=result
 def run_browser(suffix,closed=False):
  with socket.socket() as free:free.bind(('127.0.0.1',0));webport=free.getsockname()[1]
  webenv=env|{'DUOLINK_API_TARGET':base,'VITE_AUTH_MODE':'local','VITE_GAME_API_MODE':'mock'};out=open(audit/(a.label+'_'+suffix+'.vite.txt'),'w',encoding='utf-8');web=subprocess.Popen([str(a.node),str(ROOT/'frontend/node_modules/vite/bin/vite.js'),'--host','127.0.0.1','--port',str(webport),'--config','vite.fixture.config.ts'],cwd=ROOT/'frontend',env=webenv,stdout=out,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
  try:
   for _ in range(150):
    if web.poll() is not None:raise RuntimeError('Fixture Vite exited')
    try:
     if httpx.get(f'http://127.0.0.1:{webport}/e2e-fixtures/index.html',trust_env=False).status_code==200:break
    except httpx.HTTPError:pass
    time.sleep(.1)
   output=audit/('browser_'+suffix)
   command=[str(a.node),str(ROOT/'frontend/e2e-role-a/real-media.mjs'),'--url',f'http://127.0.0.1:{webport}','--artifacts',str(output)]
   if closed:command+=['--closed','true']
   checked=subprocess.run(command,cwd=ROOT/'frontend',env=webenv,capture_output=True,text=True,encoding='utf-8',errors='replace');(audit/(a.label+'_'+suffix+'.browser.txt')).write_text(checked.stdout+checked.stderr,encoding='utf-8');assert checked.returncode==0,'Inspect isolated browser failure log';return json.loads((output/'browser-result.json').read_text())
  finally:
   if web.poll() is None:web.terminate();web.wait(timeout=10)
   out.close()
 audio=base64.b64encode(fixture_wav()).decode()
 def registration(id='register_fixture'):return dict(request_id=id,sample_id='local_fixture',expected_revision=0,consent_version='server-voice-v1',server_storage_and_synthesis_consent=True,audio_base64=audio)
 def synthesis(profile,id='synth_fixture'):return dict(request_id=id,profile_id=profile['profile_id'],profile_version=profile['version'],session_id='fixture_session',context_id='fixture_context',message_id='fixture_message',text='합성 fixture 시험입니다.',source='DEVELOPMENT_CONFIRMED')
 try:
  phase='off';off=start('off');req('GET','/api/voice/profile',401);req('GET','/api/voice/profile',503,headers=auth());req('POST','/api/voice/profile',503,headers=auth(),json=registration());closed_browser=run_browser('off',True) if a.browser else None;stop(off)
  phase='product';product=start('product');profile=req('POST','/api/voice/profile',201,headers=auth(),json=registration()).json();status=req('GET','/api/voice/profile',200,headers=auth()).json();assert not status['engine_configured'] and not status['engine_verified'];req('POST','/api/voice/synthesis',503,headers=auth(),json=synthesis(profile));req('POST','/api/voice/profiles/'+profile['profile_id']+'/delete',200,headers=auth(),json={'expected_version':1});stop(product)
  phase='fixture';fixture=start('fixture');ids=fixture['startup']['seed_assets']
  req('GET','/api/admin/media/assets?quality=UNAPPROVED',401)
  for i,decision in [(0,'APPROVE'),(1,'REJECT')]:
   req('POST','/api/media-review/decisions',200,headers=auth('admin'),json=dict(review_id='fixture_quality_'+str(i),asset_id=ids[i],expected_asset_version=1,action='QUALITY',decision=decision,reason='Synthetic PNG only',checks=dict(scene_fit=True,composition=True,style=True)))
  unapproved=req('GET','/api/admin/media/assets?quality=UNAPPROVED',200,headers=auth('admin')).json()['assets'];assert {x['asset_id'] for x in unapproved}==set(ids[1:])
  accepted=req('GET','/api/admin/media/assets?quality=ACCEPTED',200,headers=auth('admin')).json()['assets'];assert [x['asset_id'] for x in accepted]==[ids[0]]
  assert req('GET','/api/assets/'+ids[2]+'/content?expected_version=1',409,headers=auth()).json()['code']=='ASSET_NOT_REUSABLE';req('GET','/api/assets/'+ids[0]+'/content?expected_version=2',200,headers=auth());req('GET','/api/assets/'+ids[0]+'/content?expected_version=2',404,headers=auth('other'))
  req('GET','/api/admin/media/assets',403,headers=auth('owner')|{'X-Role':'ADMIN'})
  req('GET','/api/voice/profile?owner_scope=fixture_other_scope',403,headers=auth())
  req('POST','/api/voice/profile',403,headers=auth()|{'Origin':'http://evil'},json=registration())
  req('POST','/api/voice/profile',422,headers=auth(),json=registration()|{'server_storage_and_synthesis_consent':False})
  req('POST','/api/voice/profile',413,headers=auth(),content=iter([b'{}']))
  profile=req('POST','/api/voice/profile',201,headers=auth(),json=registration()).json();assert req('POST','/api/voice/profile',201,headers=auth(),json=registration()).json()==profile
  queued=req('POST','/api/voice/synthesis',202,headers=auth(),json=synthesis(profile)).json();job=queued['job_id'];assert req('POST','/api/voice/synthesis',202,headers=auth(),json=synthesis(profile)).json()['job_id']==job
  req('GET','/api/voice/jobs/'+job,404,headers=auth('other'))
  for _ in range(40):
   status=req('GET','/api/voice/jobs/'+job,200,headers=auth()).json()
   if status['status']=='SUCCEEDED':break
   time.sleep(.1)
  assert status['status']=='SUCCEEDED'
  response=req('GET','/api/voice/jobs/'+job+'/content',200,headers=auth());assert response.content.startswith(b'RIFF') and response.headers['cache-control']=='private, no-store' and 'authorization' in response.headers['vary'].lower()
  req('GET','/api/voice/jobs/'+job+'/content',404,headers=auth('other'))
  req('POST','/api/voice/jobs/'+job+'/cancel',200,headers=auth(),json={});req('GET','/api/voice/jobs/'+job+'/content',404,headers=auth())
  req('POST','/api/voice/requests/cancel',200,headers=auth(),json={'request_id':'cancel_before_enqueue'});req('POST','/api/voice/synthesis',409,headers=auth(),json=synthesis(profile,'cancel_before_enqueue'))
  req('POST','/api/voice/profiles/'+profile['profile_id']+'/delete',404,headers=auth('other'),json={'expected_version':1});req('POST','/api/voice/profiles/'+profile['profile_id']+'/delete',409,headers=auth(),json={'expected_version':999});req('POST','/api/voice/profiles/'+profile['profile_id']+'/delete',200,headers=auth(),json={'expected_version':1})
  if a.browser:browser_result=run_browser('fixture')
  stop(fixture)
  result=dict(verdict='PASS',http_requests=len(transcript),new_voice_operations=8,total_operations=39,legacy_operations=31,real_firebase=False,personal_audio=False,real_model=False,product_synthesis_closed=True,browser_checks=len(browser_result['checks']) if browser_result else None,closed_voice_browser_checks=len(closed_browser['checks']) if closed_browser else None,processes=[dict(startup=x['startup'],shutdown=x['shutdown']) for x in processes]);(audit/(a.label+'_result.json')).write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps({k:v for k,v in result.items() if k!='processes'}))
 finally:
  for item in processes:
   if item['child'].poll() is None:stop(item)
  client.close()
if __name__=='__main__':main()
