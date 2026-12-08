"""S2 regressions: evidence, consent, current context, Memory and atomic API behavior."""
import json
from pathlib import Path
import pytest
from app.services.final_director import FinalDirector,main_ids
from app.services.final_resolver import resolve_final
from app.services.final_context import action_options,build_messages
from app.services.final_memory import declarations,recall,memory_records
from app.services.final_turn import FinalTurnProcessor
from app.schemas.common import TurnRequest
from app.schemas.story_ai import StoredMemory
from app.schemas.final_state import FinalGameState
from app.services.ollama_provider import StoryAIContextTooLarge,StoryAIInvalidResponse
from final_story_support import fixture_state,proposal,PlannedProvider
from test_final_api_s1 import factory,operations,BASE_OPERATIONS,FINAL_OPERATIONS,isolate_final_api_opt_ins
from fastapi.testclient import TestClient

def apply(s,b,text,p):
 d={};a,r=FinalDirector().apply(s,TurnRequest(request_id='s2',expected_state_version=s.state_version,message=text),b,p,diagnostics=d);return a,r,d

@pytest.mark.parametrize('kind,index,text',[
('SHARE_FEELINGS',6,'우리 감정을 솔직하게 나눠 보자'),
('SHARE_FEELINGS',6,'서로 마음을 털어놓고 이야기하자'),
('AGREE_FUTURE',16,'우리 앞으로 함께 살 계획을 정하자'),
('AGREE_FUTURE',16,'우리 미래와 결혼을 함께 준비하자'),
('CANCEL_FUTURE',17,'결혼 계획과 약속은 취소할게'),
('CANCEL_FUTURE',17,'미래에 대한 합의는 철회할게'),
])
def test_varied_explicit_mutual_utterances(kind,index,text):
 s,b=fixture_state(index);p=proposal(kind,'character_01');r=resolve_final(s,b,text,p,());assert r['type']==kind

@pytest.mark.parametrize('text',['만약 우리 감정을 솔직히 이야기한다면?','친구가 미래와 결혼을 함께 준비하자고 했어','우리 미래를 함께 준비하지 않을래','"우리 앞으로 함께 살 계획을 정하자"','네가 결혼했으면 좋겠다','내 친구가 나한테 멍청하다고 했어'])
def test_hypothetical_quote_negation_third_party_never_authorizes(text):
 s,b=fixture_state(16);a,r,d=apply(s,b,text,proposal('AGREE_FUTURE','character_01'));assert not d['approved'] and a.relationships==s.relationships and a.story==s.story and a.final_story.future_records==s.final_story.future_records

@pytest.mark.parametrize('kind,index,text',[
('SHARE_FEELINGS',6,'서로의 마음을 솔직하게 이야기하자.'),('CONFESS',7,'우리 사귀자.'),('RESOLVE_CONFLICT',10,'사과와 행동 개선을 바탕으로 다시 합의하자.'),('AGREE_FUTURE',16,'우리 함께할 미래와 결혼 계획에 합의하자.'),('PROPOSE',17,'나랑 결혼해 줄래?')])
@pytest.mark.parametrize('remote',[False,True])
def test_specialized_relationship_actions_obey_event_locations(kind,index,text,remote):
 s,b=fixture_state(index);s.scene.location_id='loc_home' if remote else 'loc_office';s.final_story.remote=remote
 a,r,d=apply(s,b,text,proposal(kind,'character_01'));assert not d['approved'] and d['reason']=='relationship_event_wrong_location';assert a.relationships==s.relationships and a.story==s.story and a.final_story.relationship_attempts==s.final_story.relationship_attempts

def test_breakup_remains_valid_any_location_without_new_consent():
 s,b=fixture_state(10);s.scene.location_id='loc_home';s.final_story.remote=True
 a,_,d=apply(s,b,'우리 헤어지자.',proposal('BREAKUP','character_01',reaction='DECLINE'));assert d['approved'] and a.story.ending_id=='BAD'

@pytest.mark.parametrize('index',[0,2,6,10,14,17])
def test_current_action_options_never_grant_early_relationship_permissions(index):
 s,b=fixture_state(index);opts=action_options(s,b);kinds={x['type'] for x in opts}
 if index<6:assert not {'CONFESS','PROPOSE','AGREE_FUTURE'}&kinds
 if index<14:assert 'AGREE_FUTURE' not in kinds and 'PROPOSE' not in kinds
 for x in opts:
  if x['type']=='EVENT':assert x['target_id']==s.story.active_event_id
  if x['type']=='INVITE':assert x['target_id'] in next(l.neighbors for l in b.locations if l.location_id==s.scene.location_id)

def test_private_profile_and_future_story_not_in_model_prompt():
 s,b=fixture_state(0);s.final_story.profile.major='비밀암호전공';msgs=build_messages(s,b,'안녕하세요.',[],[],4096);raw=str(msgs);assert '비밀암호전공' not in raw and 'event_18' not in raw and 'ending_' not in raw
 assert sum(len(m['content'].encode()) for m in msgs)<=(4096-768)*2
 with pytest.raises(StoryAIContextTooLarge):build_messages(s,b,'가'*4000,[],[],4096)

@pytest.mark.parametrize('reaction',['ACCEPT','DECLINE','UNDECIDED'])
def test_invitation_repair_never_invents_character_consent(reaction):
 s,b=fixture_state(2);s.scene.location_id='loc_library'
 a,_,d=apply(s,b,'같이 카페 갈래요?',proposal('BOND','character_01',reaction=reaction));assert a.scene.location_id=='loc_library'
 assert bool(a.pending_actions)==(reaction=='ACCEPT')

def test_social_observation_wrong_invitation_is_ordinary_dialogue_no_reward():
 s,b=fixture_state(6);a,_,d=apply(s,b,'같이 있어서 좋아요.',proposal('INVITE','loc_cafe'));assert not d['approved'] and a.relationships==s.relationships and not a.pending_actions and a.scene==s.scene

@pytest.mark.parametrize('text,expected',[('제 이름은 지훈이에요.',{'name':'지훈'}),('저는 지훈이라고 해요.',{'name':'지훈'}),('제 전공은 컴퓨터공학이에요.',{'major':'컴퓨터공학'}),('저는 컴퓨터공학 전공이에요.',{'major':'컴퓨터공학'}),('저는 개발자가 되고 싶어요.',{'career_goal':'개발자'}),('친구가 제 이름은 지훈이에요 라고 했어.',{}),('만약 제 이름은 지훈이에요.',{}),('제 이름은 지훈이에요?',{})])
def test_only_explicit_first_person_profile_declarations(text,expected):assert declarations(text)==expected

@pytest.mark.parametrize('question,needle', [('제 이름을 기억해요?','유나'),('제 전공은 뭐예요?','디자인'),('제 진로를 기억해요?','디자이너'),('제가 좋아하는 음식은 뭐였죠?','초밥'),('제 취미는 뭐예요?','독서')])
def test_typed_latest_recall_separates_food_hobby(question,needle):
 s,b=fixture_state(2);s.final_story.known_profile={'name':'유나','major':'디자인','career_goal':'디자이너'};s.final_story.disclosure_sources={k:'source' for k in s.final_story.known_profile}
 facts=[StoredMemory(fact_type='favorite_food',content='제가 좋아하는 음식은 초밥이에요',source_message_id=6),StoredMemory(fact_type='preference',content='제 취미는 독서예요',source_message_id=5)]
 assert needle in recall(s,question,facts)

def test_no_private_profile_recall_or_third_party_query():
 s,b=fixture_state(0);s.final_story.profile.name='비공개';assert '비공개' not in recall(s,'제 이름 기억해요?',[]);assert recall(s,'친구 이름 기억해요?',[]) is None and recall(s,'서윤 이름 기억해요?',[]) is None

class Scripted:
 context=4096;allow_dialogue_repair=True
 def __init__(self,values):self.values=iter(values);self.calls=[]
 def generate(self,messages,response_model=None):self.calls.append(messages);v=next(self.values);return v

def test_dialogue_repair_is_one_extra_call_and_cannot_apply_new_action():
 s,b=fixture_state(2);s.scene.location_id='loc_library';provider=Scripted([proposal('INVITE','loc_cafe',reply='카페에 도착했어요.'),proposal('PROPOSE','character_01',reply='카페에 같이 가요.')]);req=TurnRequest(request_id='repair',expected_state_version=0,message='같이 카페 갈래요?')
 a,msg,_=FinalTurnProcessor(provider).process(s,req,b,[],[]);assert len(provider.calls)==2 and a.scene.location_id=='loc_library' and a.pending_actions[0].target_id=='loc_cafe' and a.relationships==s.relationships and msg.content=='카페에 같이 가요.'

def test_good_first_dialogue_is_reused_without_second_call():
 s,b=fixture_state(0);provider=Scripted([proposal(reply='수업이 곧 시작하겠네요. 오늘은 어떤 이야기를 하게 될까요?')]);req=TurnRequest(request_id='one',expected_state_version=0,message='오늘 수업 어때요?');a,msg,_=FinalTurnProcessor(provider).process(s,req,b,[],[]);assert len(provider.calls)==1 and a.state_version==1

def test_explicit_env_opt_in_preserves_default_operations(monkeypatch,tmp_path):
 monkeypatch.delenv('DUOLINK_FINAL_API',raising=False);assert operations(factory(tmp_path/'a',PlannedProvider(),None))==BASE_OPERATIONS and len(BASE_OPERATIONS)==43
 monkeypatch.setenv('DUOLINK_FINAL_API','1');assert operations(factory(tmp_path/'b',PlannedProvider(),None))==BASE_OPERATIONS|FINAL_OPERATIONS and len(BASE_OPERATIONS|FINAL_OPERATIONS)==48
 monkeypatch.setenv('DUOLINK_FINAL_API','maybe')
 with pytest.raises(ValueError):factory(tmp_path/'c',PlannedProvider(),None)

def test_real_api_memory_provenance_restart_privacy_and_direct_recall(tmp_path):
 provider=PlannedProvider();make=lambda:factory(tmp_path,provider)
 with TestClient(make()) as c:
  new=c.post('/api/sessions',json={'world_id':'duolink_final','profile':{'name':'비공개이름','major':'비공개전공'}}).json();sid=new['state']['session_id'];headers={'Authorization':'Bearer '+new['session_token']};url='/api/sessions/'+sid;version=0
  opening=c.get(url+'/final',headers=headers).json()['opening_reply'];assert opening and c.get(url+'/messages',headers=headers).json()['messages']==[]
  for text in ['제 이름은 민준이에요.','제 이름은 유나예요.','제가 좋아하는 음식은 초밥이에요.','제 취미는 독서예요.']:
   provider.set(text,proposal());body=dict(request_id='m'+str(version),expected_state_version=version,message=text);r=c.post(url+'/turns',headers=headers,json=body);assert r.status_code==200,r.text;assert c.post(url+'/turns',headers=headers,json=body).json()==r.json();version+=1
  state=c.app.state.game_store.get_state(sid,new['session_token']);assert state.final_story.known_profile['name']=='유나' and state.final_story.disclosure_message_ids['name']==3
  history,memories=c.app.state.game_store.story_context(sid,new['session_token'],state);assert {m.fact_type for m in memories}=={'favorite_food','preference'} and all(m.source_message_id in {5,7} for m in memories)
 calls=len(provider.calls)
 with TestClient(make()) as c:
  assert c.get(url+'/final',headers=headers).json()['opening_reply']==opening
  for q,expected in [('제 이름 기억해요?','유나'),('제가 좋아하는 음식은 뭐예요?','초밥'),('제 취미는 뭐예요?','독서'),('제 전공 기억해요?','아직')]:
   before=c.get(url,headers=headers).json();r=c.post(url+'/turns',headers=headers,json=dict(request_id='r'+str(version),expected_state_version=version,message=q));assert r.status_code==200,r.text;assert expected in r.json()['messages'][1]['content'];after=c.get(url,headers=headers).json();assert after['relationships']==before['relationships'] and after['story']==before['story'];version+=1
  assert len(provider.calls)==calls
  other=c.post('/api/sessions',json={'world_id':'duolink_final','profile':{'name':'다른사람'}}).json();assert c.get(url+'/final',headers={'Authorization':'Bearer '+other['session_token']}).status_code==404


@pytest.mark.parametrize('eid,text',[
('sub_01_cafe','우리 커피 마시면서 이야기해요.'),('sub_02_rain','우산을 함께 쓰고 가자.'),('sub_03_dinner','우리 저녁 먹으면서 얘기하자.'),('sub_04_photo','우리 사진 찍자.'),('sub_05_exam','시험을 같이 준비하자.'),('sub_06_festival','우리 축제 구경하자.'),('sub_07_movie','우리 영화 보자.'),('sub_08_birthday','생일을 축하하고 함께 보내자.'),('sub_09_past_love','네 예전 연애 이야기를 들려줄래요.'),('sub_10_night_chat','오늘 밤에 이야기하자.'),('sub_11_work','직장에서 힘들었던 이야기를 들어 줄게.'),('sub_12_gift','이 작은 선물을 받아 줘.'),
])
def test_sub_events_accept_meaningful_paraphrases(eid,text):
 s,b=fixture_state(sub=eid);rule=b.final_policy.events[eid];r=resolve_final(s,b,text,proposal('SUB_EVENT',eid,rule.positive),());assert r['type']=='SUB_EVENT' and r['outcome']==rule.positive

@pytest.mark.parametrize('index,text',[(0,'안녕하세요. 만나서 반갑습니다.'),(1,'우리 팀 프로젝트 역할을 나누고 진행하자.'),(2,'자료를 조사하고 함께 준비하자.'),(3,'발표 자료를 함께 수정하고 해결했어요.'),(4,'우리 발표 잘했어요. 수고했어요.'),(5,'오늘 같이 만나서 즐거웠어요.'),(6,'서로 마음을 솔직하게 이야기하자.'),(8,'취업 소식을 들려 주세요.'),(9,'네 진로와 선택을 존중하고 응원해.'),(10,'서로의 진로와 선택을 존중하자.'),(11,'우리 졸업을 축하하자.'),(12,'우리 마지막 캠퍼스를 돌아보자.'),(14,'우리 새 생활을 서로 응원하자.'),(15,'우리 기념일을 함께 보내자.')])
def test_current_main_event_paraphrase_keeps_event_identity(index,text):
 s,b=fixture_state(index);eid=main_ids(b)[index];r=resolve_final(s,b,text,proposal('EVENT',eid,b.final_policy.events[eid].positive),());assert r['type']=='EVENT' and r['target']==eid

@pytest.mark.parametrize('reaction',['DECLINE','UNDECIDED'])
@pytest.mark.parametrize('index,kind,text',[(7,'CONFESS','우리 사귀자.'),(16,'AGREE_FUTURE','우리 미래와 결혼을 함께 준비하자.'),(17,'PROPOSE','나랑 결혼해 줄래?')])
def test_model_decline_never_becomes_acceptance(index,kind,text,reaction):
 s,b=fixture_state(index);a,_,d=apply(s,b,text,proposal(kind,'character_01',reaction=reaction));assert a.relationships['character_01'].status!='ENGAGED'
 if kind=='CONFESS':assert not a.final_story.ever_dated
 if kind=='AGREE_FUTURE':assert not a.final_story.facts['future_agreed']
 if kind=='PROPOSE':assert a.story.ending_id is None

def test_optional_long_disclosures_trim_without_exposing_private_settings():
 s,b=fixture_state(0);f=s.final_story;f.known_profile={'name':'민준','major':'공학'*50,'career_goal':'개발'*80,'introduction':'자기소개'*125};f.disclosure_sources={k:'source' for k in f.known_profile};msgs=build_messages(s,b,'오늘 수업 어때요?',[],[],4096);assert sum(len(m['content'].encode()) for m in msgs)<=(4096-768)*2


def test_valid_social_career_support_is_not_reinterpreted_as_event_completion():
 s,b=fixture_state(10);s.final_story.facts['conflict']=True;s.final_story.facts['improved']=False
 a,_,d=apply(s,b,'너의 진로와 디자인 일을 응원해.',proposal('SOCIAL','character_01',social='support_career'))
 assert d['action']=='SOCIAL' and a.story==s.story and a.final_story.facts['conflict'] and a.final_story.facts['improved']


@pytest.mark.parametrize('target,name,start',[('loc_library','도서관','loc_classroom'),('loc_cafe','카페','loc_library'),('loc_campus','캠퍼스','loc_classroom')])
@pytest.mark.parametrize('verb',['이동할게요','출발할게요','가요'])
def test_natural_location_particles_require_real_agreement(target,name,start,verb):
 s,b=fixture_state(2);s.scene.location_id=start
 no,_,d=apply(s,b,'이제 '+name+'으로 '+verb+'.',proposal('MOVE',target));assert not d['approved'] and no.scene.location_id==start
 invited,_,d=apply(s,b,'같이 '+name+' 갈래요?',proposal('INVITE',target));assert d['approved'] and invited.scene.location_id==start
 moved,_,d=apply(invited,b,'이제 '+name+'으로 '+verb+'.',proposal('MOVE',target));assert d['approved'] and moved.scene.location_id==target and not moved.pending_actions

def test_normal_final_factory_uses_real_ollama_without_injected_provider(tmp_path):
 from app.services.ollama_provider import OllamaProvider
 with TestClient(factory(tmp_path,None)) as c:
  assert type(c.app.state.story_processor.provider) is OllamaProvider
  r=c.post('/api/sessions',json={'world_id':'duolink_final','profile':{'name':'민준'}});assert r.status_code==201
  assert operations(c.app)==BASE_OPERATIONS|FINAL_OPERATIONS and len(operations(c.app))==48


def test_live_event_paraphrase_accepts_our_prefix_without_relaxing_consent():
 s,b=fixture_state(2);text='우리 과제 자료를 함께 준비하고 정리했어요.';a,_,d=apply(s,b,text,proposal('EVENT','event_03_first_project','cooperative'));assert d['approved'] and a.story.event_status['event_03_first_project']=='COMPLETED'

def test_single_reclassification_can_recover_event_but_preserves_original_reaction():
 s,b=fixture_state(2);p=Scripted([proposal('MOVE','loc_library'),proposal('EVENT','event_03_first_project','cooperative',reaction='ACCEPT')]);text='우리 과제 자료를 함께 준비하고 정리했어요.'
 a,_,_=FinalTurnProcessor(p).process(s,TurnRequest(request_id='classification',expected_state_version=0,message=text),b,[],[]);assert len(p.calls)==2 and a.story.event_status['event_03_first_project']=='COMPLETED'

def test_dialogue_guard_detects_observed_self_intro_and_departure_errors():
 from app.services.final_turn import dialogue_valid
 s,b=fixture_state(2)
 assert not dialogue_valid('저는 한서윤이라니 반갑네요.',s,dict(action='NONE',approved=False),'',[])
 assert not dialogue_valid('그럼 이제 도서관으로 출발할까요?',s,dict(action='MOVE',approved=True),'',[])


@pytest.mark.parametrize('text,allowed',[('자료를 함께 수정해서 문제를 해결하자.',{'NONE','SOCIAL'}),('만약 우리가 사귀게 된다면?',{'NONE'}),('친구가 나한테 멍청하다고 했어.',{'NONE'})])
def test_utterance_grammar_excludes_unrelated_movement_without_forging_consent(text,allowed):
 from app.services.final_context import utterance_options,constrained_proposal
 s,b=fixture_state(3);s.final_story.facts['project_solution']=False;opts=utterance_options(s,b,text,[]);assert {x['type'] for x in opts}==allowed
 messages=build_messages(s,b,text,[],[]);schema=constrained_proposal(messages).model_json_schema();action=schema['$defs']['FinalActionNow']['properties']['type'];assert 'INVITE' not in str(action) and 'MOVE' not in str(action)

def test_actual_ollama_transport_receives_current_utterance_schema_no_mock_fallback():
 import httpx
 from app.services.ollama_provider import OllamaProvider
 captured=[]
 def transport(request):
  payload=json.loads(request.content);captured.append(payload);return httpx.Response(200,json={'done':True,'done_reason':'stop','message':{'content':proposal('SOCIAL','character_01',social='solve_problem_together',reply='자료를 같이 수정하고 정리해요.').model_dump_json()}})
 s,b=fixture_state(3);s.final_story.facts['project_solution']=False;p=OllamaProvider(transport=httpx.MockTransport(transport));req=TurnRequest(request_id='grammar',expected_state_version=0,message='자료를 함께 수정해서 문제를 해결하자.')
 a,_,_=FinalTurnProcessor(p).process(s,req,b,[],[]);assert a.final_story.facts['project_solution'] and len(captured)==1
 assert 'MOVE' not in str(captured[0]['format']['$defs']['FinalActionNow'])
 assert captured[0]['options']=={'num_ctx':4096,'num_predict':256,'temperature':0.2,'seed':42}

def test_constrained_output_still_cannot_change_reaction_or_skip_director_conditions():
 from app.services.final_context import constrained_proposal
 s,b=fixture_state(2);s.scene.location_id='loc_library';msgs=build_messages(s,b,'같이 카페 갈래요?',[],[]);model=constrained_proposal(msgs);declined=proposal('INVITE','loc_cafe',reaction='DECLINE');model.model_validate(declined.model_dump())
 a,_,d=apply(s,b,'같이 카페 갈래요?',declined);assert not d['approved'] and not a.pending_actions and a.scene.location_id=='loc_library'


def test_short_refusal_uses_actual_recent_pending_source_not_a_fixed_reply_phrase():
 from types import SimpleNamespace
 s,b=fixture_state(2);s.scene.location_id='loc_library';pending,_,d=apply(s,b,'같이 카페 갈래요?',proposal('INVITE','loc_cafe'));assert d['approved']
 recent=[SimpleNamespace(speaker='CHARACTER',content='좋은 생각이네요. 같이 시간을 보내고 싶어요.',turn_id='s2')]
 a,_,d=apply_with_history(pending,b,'싫어요.',proposal('NONE'),recent);assert not a.pending_actions and d['approved']
 unrelated=[SimpleNamespace(speaker='CHARACTER',content='과제가 조금 어렵네요.',turn_id='unrelated')]
 a,_,d=apply_with_history(pending,b,'싫어요.',proposal('NONE'),unrelated);assert a.pending_actions and not d['approved']

def apply_with_history(s,b,text,p,history):
 d={};a,r=FinalDirector().apply(s,TurnRequest(request_id='context_refusal',expected_state_version=s.state_version,message=text),b,p,history=history,diagnostics=d);return a,r,d


def test_live_constrained_schema_requires_explicit_outcome_and_social_kind():
 from app.services.final_context import constrained_proposal
 s,b=fixture_state(2);messages=build_messages(s,b,'우리 과제 자료를 함께 준비하고 정리했어요.',[],[]);model=constrained_proposal(messages);assert {'event_outcome','social_kind'}<=set(model.model_json_schema()['required'])
 assert messages[-1]['content'].endswith('우리 과제 자료를 함께 준비하고 정리했어요.')
 with pytest.raises(Exception):model.model_validate(proposal('EVENT','event_03_first_project').model_dump(exclude={'event_outcome','social_kind'}))


def narration_transition_fixture():
 old,bundle=fixture_state(1);new,_=fixture_state(2)
 # Narration unit fixtures only: no API full-play, DB write or state approval.
 old.scene.location_id=new.scene.location_id='loc_classroom'
 return old,new,bundle

def test_narration_uses_changed_event_for_real_authored_route_without_mutating_state():
 from app.services.final_guidance import route_description
 from app.services.final_narration import transition_cues
 old,new,bundle=narration_transition_fixture()
 event=next(e for e in bundle.events if e.event_id==new.story.active_event_id)
 expected=route_description(new,bundle,event)
 assert expected is not None and old.story.active_event_id!=event.event_id
 before=(old.model_dump(),new.model_dump())
 assert expected in transition_cues(old,new,bundle)
 assert (old.model_dump(),new.model_dump())==before

def test_narration_does_not_invent_a_route_for_unchanged_missing_or_arrived_events():
 from app.services.final_guidance import route_description
 from app.services.final_narration import transition_cues
 old,new,bundle=narration_transition_fixture()
 event=next(e for e in bundle.events if e.event_id==new.story.active_event_id)
 expected=route_description(new,bundle,event);assert expected is not None
 unchanged=new.model_copy(deep=True)
 assert expected not in transition_cues(unchanged,new,bundle)
 arrived=new.model_copy(deep=True);arrived.scene.location_id=event.allowed_locations[0]
 assert route_description(arrived,bundle,event) is None
 assert expected not in transition_cues(old,arrived,bundle)
 absent=new.model_copy(deep=True);absent.story.active_event_id=None
 absent.story.event_status={key:'COMPLETED' if value=='ACTIVE' else value for key,value in absent.story.event_status.items()}
 assert route_description(absent,bundle,None) is None and expected not in transition_cues(old,absent,bundle)
 assert all(len(transition_cues(old,s,bundle))<=12 for s in (new,arrived,absent))

def test_narration_preserves_relationship_and_ending_cues_without_state_authority():
 from app.services.final_narration import transition_cues
 old,new,bundle=narration_transition_fixture();character=new.scene.character_id
 new.relationships[character].status='DATING'
 before=(old.model_dump(),new.model_dump())
 assert '서로의 마음을 확인한 두 사람은 연인으로 새로운 이야기를 시작했다.' in transition_cues(old,new,bundle)
 assert (old.model_dump(),new.model_dump())==before
 for ending,line in [('NORMAL','마지막 학기를 지나 각자의 길로 향하는 두 사람의 이야기가 끝을 맺었다.'),
                     ('BAD','함께한 추억을 남긴 채 두 사람의 이야기가 끝을 맺었다.'),
                     ('HAPPY','함께할 미래를 약속하며 두 사람의 이야기가 끝을 맺었다.')]:
  prior,_=fixture_state({'NORMAL':13,'BAD':8,'HAPPY':17}[ending])
  if ending=='NORMAL':prior.relationships[character].status='FRIENDS';prior.final_story.ever_dated=False
  ended=prior.model_copy(deep=True);ended.story.ending_id=ending;ended.story.active_event_id=None
  ended.story.event_status={key:'COMPLETED' if value=='ACTIVE' else value for key,value in ended.story.event_status.items()}
  ended.relationships[character].status={'NORMAL':'FRIENDS','BAD':'BROKEN_UP','HAPPY':'ENGAGED'}[ending]
  saved=ended.model_dump();cues=transition_cues(prior,ended,bundle)
  if ending=='BAD':assert '두 사람은 연인으로 함께한 시간에 마침표를 찍었다.' in cues
  if ending=='HAPPY':assert '서로의 뜻을 확인한 약속이 두 사람의 미래로 이어졌다.' in cues
  assert line in cues and len(cues)==len(set(cues)) and len(cues)<=12 and ended.model_dump()==saved
