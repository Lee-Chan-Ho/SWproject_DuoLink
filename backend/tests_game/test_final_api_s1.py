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

def test_default_operations_preserved_and_final_operations_are_opt_in(tmp_path):
 base=factory(tmp_path/'b',PlannedProvider(),False);extra=factory(tmp_path/'e',PlannedProvider())
 account_settings={('GET','/api/auth/signup/policy'),('POST','/api/auth/signup'),
                   ('GET','/api/auth/updates'),('DELETE','/api/auth/updates')}
 assert account_settings<=operations(base)
 assert len(operations(base)-account_settings)==39 and operations(base)<operations(extra)
 assert operations(extra)-operations(base)=={
  ('GET','/api/sessions/{session_id}/final'),('POST','/api/sessions/{session_id}/profile'),
  ('GET','/api/sessions/{session_id}/final/artwork/{context_id}'),
  ('GET','/api/sessions/{session_id}/final/voice'),('POST','/api/sessions/{session_id}/final/voice'),
 }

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
