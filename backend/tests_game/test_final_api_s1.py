import json,threading
from pathlib import Path
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.services.final_director import main_ids
from app.schemas.game import GameState,TurnResult
from app.services.scenario_loader import ScenarioRegistry
from app.config import get_scenario_path
from final_story_support import ApiPlay,PlannedProvider,proposal
from validation_support import settings,verifier

def factory(directory,provider,enabled=True):return create_app(directory/'game.sqlite3',story_mode='director',provider=provider,media_settings=replace(settings(directory),generation_enabled=False),session_verifier=verifier(),enable_final_api=enabled)
def operations(app):return {(m.upper(),p) for p,v in app.openapi()['paths'].items() for m in v if m in {'get','post','put','delete','patch','head','options'}}


LEGACY_OPERATIONS={tuple(item) for item in json.loads((Path(__file__).resolve().parents[1]/'tests_support/api_baseline.json').read_text(encoding='utf-8'))}
VOICE_OPERATIONS={
 ('GET','/api/voice/profile'),('POST','/api/voice/profile'),
 ('POST','/api/voice/profiles/{profile_id}/delete'),('POST','/api/voice/synthesis'),
 ('GET','/api/voice/jobs/{job_id}'),('POST','/api/voice/requests/cancel'),
 ('POST','/api/voice/jobs/{job_id}/cancel'),('GET','/api/voice/jobs/{job_id}/content'),
}
SIGNUP_UPDATE_OPERATIONS={
 ('GET','/api/auth/signup/policy'),('POST','/api/auth/signup'),
 ('GET','/api/auth/updates'),('DELETE','/api/auth/updates'),
}
BASE_OPERATIONS=LEGACY_OPERATIONS|VOICE_OPERATIONS|SIGNUP_UPDATE_OPERATIONS
FINAL_OPERATIONS={
 ('GET','/api/sessions/{session_id}/final'),('POST','/api/sessions/{session_id}/profile'),
 ('GET','/api/sessions/{session_id}/final/artwork/{context_id}'),
 ('GET','/api/sessions/{session_id}/final/voice'),('POST','/api/sessions/{session_id}/final/voice'),
}
SUGGESTION_OPERATIONS={('GET','/api/sessions/{session_id}/suggestions'),('POST','/api/sessions/{session_id}/suggestions')}
TIMELINE_OPERATIONS={('GET','/api/sessions/{session_id}/timeline')}
FIREBASE_GAME_OPERATIONS={
 ('GET','/api/account/game/latest'),('GET','/api/account/game/voice'),
 ('POST','/api/account/game/voice/preview'),('POST','/api/account/game/voice/npc-preview'),
}

@pytest.fixture(autouse=True)
def isolate_final_api_opt_ins(monkeypatch):
 for name in ('DUOLINK_FINAL_API','DUOLINK_SUGGESTIONS','DUOLINK_NARRATION','DUOLINK_FIREBASE_GAME_ACCOUNTS','DUOLINK_MODERATION'):
  monkeypatch.setenv(name,'0')
 monkeypatch.setenv('DUOLINK_STORY_PROVIDER','ollama')

def test_default_operations_preserved_and_final_operations_are_opt_in(tmp_path):
 base=factory(tmp_path/'b',PlannedProvider(),False);extra=factory(tmp_path/'e',PlannedProvider())
 assert len(BASE_OPERATIONS)==43 and operations(base)==BASE_OPERATIONS
 assert operations(base)<operations(extra) and len(operations(extra))==48
 assert operations(extra)-operations(base)==FINAL_OPERATIONS

@pytest.mark.parametrize('suggestions,narration,accounts,count',[
 (False,False,False,48),(True,False,False,50),(False,True,False,49),
 (False,False,True,52),(True,True,True,55),
])
def test_each_final_opt_in_adds_only_its_explicit_operations(tmp_path,monkeypatch,suggestions,narration,accounts,count):
 for name,value in [('DUOLINK_SUGGESTIONS',suggestions),('DUOLINK_NARRATION',narration),('DUOLINK_FIREBASE_GAME_ACCOUNTS',accounts)]:
  monkeypatch.setenv(name,'1' if value else '0')
 app=factory(tmp_path,PlannedProvider())
 expected=BASE_OPERATIONS|FINAL_OPERATIONS
 if suggestions:expected|=SUGGESTION_OPERATIONS
 if narration:expected|=TIMELINE_OPERATIONS
 if accounts:expected|=FIREBASE_GAME_OPERATIONS
 assert operations(app)==expected and len(operations(app))==count

def test_suggestion_get_and_post_are_absent_without_the_final_api(tmp_path,monkeypatch):
 monkeypatch.setenv('DUOLINK_SUGGESTIONS','1');monkeypatch.setenv('DUOLINK_NARRATION','1')
 app=factory(tmp_path,PlannedProvider(),False)
 assert operations(app)==BASE_OPERATIONS and operations(app).isdisjoint(SUGGESTION_OPERATIONS|TIMELINE_OPERATIONS)


def test_profile_settings_update_is_private_atomic_versioned_and_idempotent(tmp_path):
 play=ApiPlay(tmp_path)
 try:
  assert 'final_story' not in play.get();GameState.model_validate(play.get());assert play.snapshot()['known_profile']=={}
  body={'request_id':'profile_1','expected_state_version':0,'profile':{'name':'유나','age':24,'major':'디자인','career_goal':'기획','introduction':'안녕하세요'}}
  url='/api/sessions/'+play.sid+'/profile';r=play.client.post(url,headers=play.headers,json=body);assert r.status_code==200 and r.json()['profile']['name']=='유나'
  assert play.snapshot()['profile']['name']=='유나' and play.snapshot()['known_profile']=={} and play.messages()==[]
  assert play.client.post(url,headers=play.headers,json=body).json()==r.json()
  conflict=play.client.post(url,headers=play.headers,json={**body,'profile':{'name':'다른이름'}});assert conflict.status_code==409 and conflict.json()['detail']['code']=='REQUEST_CONFLICT'
  stale=play.client.post(url,headers=play.headers,json={**body,'request_id':'profile_2'});assert stale.status_code==409 and stale.json()['detail']['code']=='STATE_CONFLICT'
  assert play.client.get('/api/sessions/'+play.sid+'/final').status_code==401
  play.turn('제 이름은 공개이름이에요.',proposal('DISCLOSE','name'));assert play.snapshot()['known_profile']['name']=='공개이름' and play.snapshot()['profile']['name']=='유나'
  play.restart();assert play.snapshot()['known_profile']['name']=='공개이름'
 finally:play.close()

def test_required_final_profile_and_legacy_create_dto_unchanged(tmp_path):
 with TestClient(factory(tmp_path,PlannedProvider())) as c:
  missing=c.post('/api/sessions',json={'world_id':'duolink_final'});assert missing.status_code==422 and missing.json()['detail']['code']=='PROFILE_REQUIRED'
  for world in ['test_world','director_demo']:
   r=c.post('/api/sessions',json={'world_id':world});assert r.status_code==201;GameState.model_validate(r.json()['state']);assert set(r.json())=={'state','session_token'}
   assert c.post('/api/sessions',json={'world_id':world,'profile':{'name':'민준'}}).status_code==422

def test_profile_race_does_not_commit_stale_turn_or_messages(tmp_path):
 started=threading.Event();release=threading.Event()
 class Slow:
  context=4096
  def generate(self,messages,response_model=None):started.set();assert release.wait(10);return proposal()
 with TestClient(factory(tmp_path,Slow())) as c:
  new=c.post('/api/sessions',json={'world_id':'duolink_final','profile':{'name':'민준'}}).json();sid=new['state']['session_id'];headers={'Authorization':'Bearer '+new['session_token']}
  with ThreadPoolExecutor(1) as pool:
   turn=pool.submit(c.post,'/api/sessions/'+sid+'/turns',headers=headers,json={'request_id':'slow','expected_state_version':0,'message':'이야기해요.'})
   try:
    assert started.wait(10);r=c.post('/api/sessions/'+sid+'/profile',headers=headers,json={'request_id':'profile','expected_state_version':0,'profile':{'name':'유나'}});assert r.status_code==200
   finally:release.set()
   result=turn.result(timeout=10);assert result.status_code==409 and result.json()['detail']['code']=='STATE_CONFLICT'
  assert c.get('/api/sessions/'+sid+'/messages',headers=headers).json()['messages']==[] and c.get('/api/sessions/'+sid,headers=headers).json()['state_version']==1

@pytest.mark.parametrize('ending',['NORMAL','BAD','HAPPY'])
def test_full_story_via_real_game_api_no_state_injection(tmp_path,ending):
 play=ApiPlay(tmp_path/'play');m=main_ids(play.bundle);subs=[]
 try:
  play.turn('제 이름은 민준이에요.',proposal('DISCLOSE','name'));assert play.snapshot()['known_profile']['name']=='민준'
  def sub(eid):play.event(eid);subs.append(eid)
  for i,eid in enumerate(m):
   if ending=='HAPPY':
    if i==1:sub('sub_02_rain')
    if i==2:
     for s in ['sub_01_cafe','sub_03_dinner','sub_10_night_chat','sub_04_photo','sub_05_exam']:sub(s)
    if i==6:
     for s in ['sub_06_festival','sub_07_movie','sub_12_gift']:sub(s)
    if i==8:sub('sub_09_past_love')
    if i==15:
     for s in ['sub_08_birthday','sub_11_work']:sub(s)
   # The non-romantic route can finish academic events without positive romance outcomes.
   outcome=None
   if ending=='NORMAL':
    outcome={0:'ordinary_impression',1:'failed',2:'ordinary',3:'indifferent',4:'unsatisfactory',5:'skipped',6:'not_disclosed',7:'skipped',8:'ordinary',9:'uncertain',10:'friend_support',11:'ordinary',12:'declined',13:'parted'}[i]
   play.event(eid,outcome)
   if i==4:play.restart()
   if ending=='BAD' and i==7:
    assert play.snapshot()['ever_dated'] and play.get()['relationships']['character_01']['status']=='DATING'
    play.turn('우리 헤어지자.',proposal('BREAKUP','character_01'));break
   if play.get()['story']['ending_id']:break
  play.ended(ending)
  if ending=='HAPPY':assert len(subs)==12 and len(set(subs))==12 and sum(k.startswith('sub_') for k in play.get()['story']['event_results'])==12
  if ending=='NORMAL':assert not play.snapshot()['ever_dated'] and play.snapshot()['chapter']==5
  report={'verdict':'PASS','kind':'DETERMINISTIC_ENGINE_PLAY_NOT_ACTUAL_MODEL','ending':ending,'turns':sum(x['kind']=='turn' for x in play.trace),'sub_events':subs,'restart_verified':True,'ended_lock':True,'all_changes_via_api':True,'trace':play.trace,'wire':play.wire,'provider_calls':len(play.provider.calls),'final_state':play.get(),'final_snapshot':play.snapshot()}
  (tmp_path/('full_play_'+ending+'.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 finally:play.close()


def availability_snapshot(client,sid,token):
 from copy import deepcopy
 store=client.app.state.game_store;state=store.get_state(sid,token)
 history,memories=store.story_context(sid,token,state)
 service=client.app.state.final_suggestions
 return (state.model_dump(),[m.model_dump() for m in history],[m.model_dump() for m in memories],
         [m.model_dump() for m in store.list_messages(sid,token)],
         deepcopy(service._entries),deepcopy(service._calls),set(service._active))

def test_suggestion_availability_auth_read_only_budget_and_post_guards(tmp_path,monkeypatch):
 monkeypatch.setenv('DUOLINK_SUGGESTIONS','1');provider=PlannedProvider()
 with TestClient(factory(tmp_path,provider)) as c:
  one=c.post('/api/sessions',json={'world_id':'duolink_final','profile':{'name':'테스트'}}).json()
  other=c.post('/api/sessions',json={'world_id':'duolink_final','profile':{'name':'다른테스트'}}).json()
  sid=one['state']['session_id'];token=one['session_token'];url='/api/sessions/'+sid+'/suggestions'
  headers={'Authorization':'Bearer '+token};wrong={'Authorization':'Bearer '+other['session_token']}
  before=availability_snapshot(c,sid,token)
  assert c.get(url).status_code==401 and c.get(url,headers=wrong).status_code==404
  response=c.get(url,headers=headers)
  assert response.status_code==200 and response.json()=={'available':True}
  # The root's existing session cache middleware keeps the final header no-store.
  assert 'no-store' in response.headers['cache-control']
  assert availability_snapshot(c,sid,token)==before and provider.calls==[]
  body={'request_id':'availability_guard','expected_state_version':999}
  assert c.post(url,json=body).status_code==401
  assert c.post(url,headers=wrong,json=body).status_code==404
  stale=c.post(url,headers=headers,json=body)
  assert stale.status_code==409 and stale.json()['detail']['code']=='STATE_CONFLICT'
  assert availability_snapshot(c,sid,token)==before and provider.calls==[]

@pytest.mark.parametrize('kind',['mock','ollama','non_final','ended'])
def test_unavailable_recommendations_do_not_generate_or_write(tmp_path,monkeypatch,kind):
 import httpx
 from app.services.ollama_provider import OllamaProvider
 from final_story_support import fixture_state
 monkeypatch.setenv('DUOLINK_SUGGESTIONS','1')
 provider=PlannedProvider();network=[]
 def unexpected(request):
  network.append(request);pytest.fail('No external provider request is permitted')
 selected=OllamaProvider(transport=httpx.MockTransport(unexpected)) if kind=='ollama' else provider
 app=create_app(tmp_path/'game.sqlite3',story_mode='mock' if kind=='mock' else 'director',provider=selected,
                media_settings=replace(settings(tmp_path),generation_enabled=False),session_verifier=verifier(),enable_final_api=True)
 with TestClient(app) as c:
  if kind=='ended':
   # A terminal-state endpoint fixture, not a full-play or forced-ending success claim.
   state,bundle=fixture_state(17);ids=main_ids(bundle)
   state.story.active_event_id=None;state.story.event_status[ids[17]]='COMPLETED'
   state.story.event_results[ids[17]]='accepted';state.story.ending_id='HAPPY'
   state.relationships['character_01'].status='ENGAGED'
   app.state.scenarios.for_state(state)
   state,token=app.state.game_store.create_session(state);sid=state.session_id
  else:
   body={'world_id':'director_demo'} if kind=='non_final' else {'world_id':'duolink_final','profile':{'name':'테스트'}}
   created=c.post('/api/sessions',json=body);assert created.status_code==201
   result=created.json();sid=result['state']['session_id'];token=result['session_token']
  before=availability_snapshot(c,sid,token)
  response=c.get('/api/sessions/'+sid+'/suggestions',headers={'Authorization':'Bearer '+token})
  assert response.status_code==200 and response.json()=={'available':False}
  assert availability_snapshot(c,sid,token)==before and provider.calls==[] and network==[]

def test_suggestion_availability_keeps_firebase_ownership_separate(tmp_path,monkeypatch):
 from validation_support import FakeVerifier,grant
 from app.media_api.schemas import RegisterScope
 monkeypatch.setenv('DUOLINK_SUGGESTIONS','1')
 alice={'Authorization':'Bearer availability-alice-fixture'};bob={'Authorization':'Bearer availability-bob-fixture'}
 caps=frozenset({'media:read'});provider=PlannedProvider()
 identity=FakeVerifier({alice['Authorization']:grant('alice','scope_alice',caps),bob['Authorization']:grant('bob','scope_bob',caps)})
 app=create_app(tmp_path/'game.sqlite3',story_mode='director',provider=provider,media_settings=replace(settings(tmp_path),generation_enabled=False),
                session_verifier=identity,enable_final_api=True,firebase_game_accounts=True)
 with TestClient(app) as c:
  for uid in ('alice','bob'):app.state.repository.register_scope(RegisterScope(scope_id='scope_'+uid,kind='USER',principal_id=uid))
  created=c.post('/api/sessions',headers=alice,json={'world_id':'duolink_final','profile':{'name':'테스트'}})
  assert created.status_code==201
  result=created.json();url='/api/sessions/'+result['state']['session_id']+'/suggestions'
  assert c.get(url).status_code==401 and c.get(url,headers=bob).status_code==404
  assert c.get(url,headers={'Authorization':'Bearer '+result['session_token']}).status_code==401
  assert c.get(url,headers=alice).json()=={'available':True} and provider.calls==[]
