"""Test-only proposals. Whole plays use public routes, never fixture state writes."""
import re,json
from app.schemas.final_state import FinalProposal,PlayerProfile
from app.services.scenario_loader import ScenarioRegistry
from app.config import get_scenario_path
from app.services.final_director import main_ids

def proposal(kind='NONE',target=None,outcome=None,reply='조금 더 이야기해요.',reaction='ACCEPT',social=None,evidence=None,intent='CHAT'):
 return FinalProposal(player_intent=intent,character_reaction=reaction,emotion='neutral',reply=reply,action={'type':kind,'target_id':target},event_outcome=outcome,social_kind=social,evidence_id=evidence)
def example(rule):return re.sub(r'\\(.)',r'\1',rule.patterns[0])
def event_proposal(b,eid,outcome=None):
 m=main_ids(b);rule=b.final_policy.events[eid];outcome=outcome or rule.positive
 if eid==m[7] and outcome in {'accepted','declined','deferred'}:return '우리 사귀자.',proposal('CONFESS','character_01',reaction={'accepted':'ACCEPT','declined':'DECLINE','deferred':'UNDECIDED'}[outcome])
 if outcome=='breakup':return '우리 헤어지자.',proposal('BREAKUP','character_01')
 if eid==m[16]:return '우리 함께할 미래와 결혼 계획에 합의하자.',proposal('AGREE_FUTURE','character_01')
 if eid==m[17]:return '나랑 결혼해 줄래?',proposal('PROPOSE','character_01')
 return example(rule.outcomes[outcome])+'.',proposal('EVENT' if rule.kind=='main' else 'SUB_EVENT',eid,outcome)

def presentation_participation():
 """An explicit normal turn, not a state fixture or synthetic completion."""
 from app.schemas.final_discussion import DiscussionProposal,ActivityMeaning
 text='조사 자료를 설명하면서 함께 발표를 시작해요.'
 reply='좋아요. 같이 발표를 시작하고 자료를 설명해요.'
 return text,proposal(reply=reply).model_copy(update={'discussion':DiscussionProposal(activity=ActivityMeaning(event_id='event_05_presentation',kind='PARTICIPATE',actor='shared',mode='CURRENT',evidence=text,character_evidence=reply))})
class PlannedProvider:
 context=4096
 def __init__(self):self.expected=None;self.next=None;self.calls=[]
 def set(self,text,p):self.expected=text;self.next=p
 def generate(self,messages,response_model=None):
  latest=json.loads(messages[1]['content'])['latest_player_message'];assert latest==self.expected
  assert response_model is FinalProposal
  self.calls.append({'input':latest,'prompt':messages,'proposal':self.next.model_dump()});return self.next.model_copy(deep=True)
def fixture_state(index=0,*,sub=None):
 r=ScenarioRegistry(get_scenario_path());b=r.get('duolink_final');m=main_ids(b)
 if sub:
  rule=b.final_policy.events[sub];chapter=max(rule.chapters);index=next(i for i,e in enumerate(m) if b.final_policy.events[e].chapter==chapter)
  if sub in {'sub_08_birthday','sub_11_work'}:index=15
  if sub=='sub_06_festival':index=6
 s=r.initial_state('duolink_final',profile=PlayerProfile(name='민준'));f=s.final_story
 for i,eid in enumerate(m):
  s.story.event_status[eid]='COMPLETED' if i<index else 'ACTIVE' if i==index else 'LOCKED'
  if i<index:s.story.event_results[eid]=b.final_policy.events[eid].positive
 s.story.active_event_id=m[index];f.chapter=b.final_policy.events[m[index]].chapter;f.day=b.final_policy.events[m[index]].day
 f.facts=dict(project_solution=True,personal_meeting=True,feelings_shared=True,job_known=index>=9,graduated=index>=12,conflict=False,future_agreed=index>=17,maintaining=index>=14,improved=False)
 rel=s.relationships['character_01'];rel.affection=100;rel.trust=100;rel.status='DATING' if index>=8 else 'FRIENDS';f.ever_dated=index>=8;f.dating_day=50 if f.ever_dated else None
 e=next(e for e in b.events if e.event_id==(sub or m[index]));s.scene.location_id=next(l for l in e.allowed_locations if f.chapter in b.final_policy.places[l].chapters);f.remote=s.scene.location_id=='loc_home'
 if index==4 and sub is None:
  # Unit branch fixtures represent a presentation already performed. Whole
  # API plays below must obtain this evidence through a real participant turn.
  from app.schemas.final_state import SceneProgress
  f.progression[m[4]]=SceneProgress(introduced_source='unit_precondition',phase='PERFORMING',player_sources=['unit_precondition'],character_sources=['unit_precondition'])
 return s,b


class ApiPlay:
 """Full-play driver. State changes only through authenticated HTTP routes."""
 def __init__(self,directory):
  from fastapi.testclient import TestClient
  from app.main import create_app
  from validation_support import settings,verifier
  from dataclasses import replace
  self.directory=directory;self.provider=PlannedProvider();self.factory=lambda:create_app(directory/'game.sqlite3',story_mode='director',provider=self.provider,media_settings=replace(settings(directory),generation_enabled=False),session_verifier=verifier(),enable_final_api=True)
  self.client=None;self.trace=[];self.wire=[];self.start()
  response=self.client.post('/api/sessions',json={'world_id':'duolink_final','profile':{'name':'민준','major':'컴퓨터공학','career_goal':'소프트웨어 개발'}});assert response.status_code==201,response.text
  data=response.json();self.sid=data['state']['session_id'];self.headers={'Authorization':'Bearer '+data['session_token']};self.state=data['state'];self.wire.append({'kind':'create','body':{**data,'session_token':'synthetic-contract-token'}})
  self.registry=ScenarioRegistry(get_scenario_path());self.bundle=self.registry.get('duolink_final')
 def start(self):
  from fastapi.testclient import TestClient
  self.client=TestClient(self.factory());self.client.__enter__()
 def close(self):
  if self.client is not None:self.client.__exit__(None,None,None);self.client=None
 def get(self):
  r=self.client.get('/api/sessions/'+self.sid,headers=self.headers);assert r.status_code==200,r.text;return r.json()
 def snapshot(self):
  r=self.client.get('/api/sessions/'+self.sid+'/final',headers=self.headers);assert r.status_code==200,r.text;return r.json()
 def messages(self):
  all_messages=[];before=None
  while True:
   query={'limit':100}
   if before:query['before_id']=before
   r=self.client.get('/api/sessions/'+self.sid+'/messages',headers=self.headers,params=query);assert r.status_code==200;r=r.json();self.wire.append({'kind':'page','body':r});all_messages=r['messages']+all_messages;before=r['next_before_id']
   if before is None:break
  return all_messages
 def restart(self):
  state=self.get();snap=self.snapshot();messages=self.messages();self.close();self.start();assert self.get()==state and self.snapshot()==snap and self.messages()==messages
  self.trace.append({'kind':'restart','preserved':True,'state_version':state['state_version']})
 def turn(self,text,p):
  self.provider.set(text,p);before=self.get();old_calls=len(self.provider.calls);body={'request_id':'play_'+str(before['state_version']),'expected_state_version':before['state_version'],'message':text}
  r=self.client.post('/api/sessions/'+self.sid+'/turns',headers=self.headers,json=body);assert r.status_code==200,r.text;result=r.json();after=self.get();snap=self.snapshot()
  assert after['state_version']==before['state_version']+1 and result['scene']==after['scene'] and result['story']==after['story'] and len(self.provider.calls)==old_calls+1
  replay=self.client.post('/api/sessions/'+self.sid+'/turns',headers=self.headers,json=body);assert replay.status_code==200 and replay.json()==result and len(self.provider.calls)==old_calls+1
  self.state=after;self.trace.append({'kind':'turn','input':text,'proposal':p.model_dump(),'before':before,'after':after,'snapshot':snap,'response':result,'replay':True});self.wire.extend([{'kind':'state','body':after},{'kind':'turn','body':result}]);return after
 def travel(self,target):
  from collections import deque
  if self.get()['scene']['location_id']==target:return
  chapter=self.snapshot()['chapter'];places={x.location_id:x for x in self.bundle.locations};start=self.get()['scene']['location_id'];queue=deque([(start,[]) ]);seen={start};path=None
  while queue:
   here,route=queue.popleft()
   if here==target:path=route;break
   for nxt in places[here].neighbors:
    if nxt not in seen and chapter in self.bundle.final_policy.places[nxt].chapters:seen.add(nxt);queue.append((nxt,route+[nxt]))
  assert path is not None,(chapter,start,target)
  for nxt in path:
   if self.bundle.final_policy.places[nxt].mode=='remote':
    after=self.turn('각자 집에서 연락하자.',proposal('CONTACT',nxt));assert after['scene']['location_id']==nxt
   else:
    name=places[nxt].name;before=self.get()['scene']['location_id'];after=self.turn('같이 '+name+' 갈래요?',proposal('INVITE',nxt,intent='INVITE'));assert after['scene']['location_id']==before and any(p['target_id']==nxt and p['status']=='ACCEPTED' for p in after['pending_actions'])
    after=self.turn('지금 '+name+'로 이동할게요.',proposal('MOVE',nxt,intent='MOVE'));assert after['scene']['location_id']==nxt and not after['pending_actions']
 def event(self,eid,outcome=None):
  rule=self.bundle.final_policy.events[eid];e=next(e for e in self.bundle.events if e.event_id==eid);chapter=self.snapshot()['chapter'];place=next(p for p in e.allowed_locations if chapter in self.bundle.final_policy.places[p].chapters);self.travel(place)
  if eid==main_ids(self.bundle)[3]:self.turn('자료를 함께 수정해서 문제를 해결하자.',proposal('SOCIAL','character_01',social='solve_problem_together'))
  if eid==main_ids(self.bundle)[4]:self.perform_presentation()
  text,p=event_proposal(self.bundle,eid,outcome);after=self.turn(text,p);expected=outcome or rule.positive;assert after['story']['event_results'].get(eid)==expected,(eid,expected,after)
  return after
 def perform_presentation(self):
  text,p=presentation_participation();return self.turn(text,p)
 def ended(self,ending):
  state=self.get();snap=self.snapshot();log=self.messages();assert state['story']['ending_id']==ending and state['story']['active_event_id'] is None and not state['pending_actions']
  r=self.client.post('/api/sessions/'+self.sid+'/turns',headers=self.headers,json={'request_id':'after_ending','expected_state_version':state['state_version'],'message':'안녕하세요.'});assert r.status_code==409 and r.json()['detail']['code']=='SESSION_ENDED';self.wire.append({'kind':'error','body':r.json()});assert self.get()==state and self.snapshot()==snap and self.messages()==log
  assert len(log)==2*sum(x['kind']=='turn' for x in self.trace)
  other=self.client.post('/api/sessions',json={'world_id':'duolink_final','profile':{'name':'새 플레이어'}}).json();assert other['state']['session_id']!=self.sid and other['state']['state_version']==0
  assert self.client.get('/api/sessions/'+self.sid,headers={'Authorization':'Bearer '+other['session_token']}).status_code==404
  self.restart()
