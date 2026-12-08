"""Risk-tier activity evidence and narration persistence; no external service."""
import pytest
from app.schemas.common import TurnRequest
from app.schemas.final_state import FinalGameState
from app.services.final_narration import transition_cues,timeline
from app.database.store import GameStore,AccessDenied,RequestConflict
from test_final_r5 import scene,run,activity


@pytest.mark.parametrize('text,reply',[
 ('저는 사진과 설명을 나란히 옮겨서 맞췄어요. 서윤 씨가 글씨를 다듬은 부분도 지금 함께 보고 싶어요.','저도 설명 글씨의 크기와 간격을 맞췄어요.'),
 ('글씨와 사진 배치를 같이 바꾼 것도 확인했고 자료도 마무리했어요.','저도 글씨 크기와 간격을 맞췄고 함께 확인했으니 자료는 더 손보지 않아도 좋겠어요.'),
 ('같이 이 자료를 손봐요. 저는 사진을 맡을게요.','좋아요. 저도 자료의 글씨를 다듬을게요.'),
])
def test_current_cooperation_executes_authored_scene_not_a_conjugation_list(text,reply):
 s,b=scene(3);s.final_story.facts.pop('project_solution',None)
 p=activity(s,'WORK',text,reply)
 # The first original source span is sufficient; unrelated later questions
 # or negation of additional work must not erase present performed work.
 if text.startswith('저는 사진'):p.discussion.activity.evidence=text.split('. ')[0]+'.'
 a,_,_=run(s,b,text,p)
 assert a.final_story.facts.get('project_solution')
 assert a.story.active_event_id==s.story.active_event_id
 assert a.final_story.reward_ledger==s.final_story.reward_ledger
 assert any('발표 자료' in v for v in transition_cues(s,a))


@pytest.mark.parametrize('text',[
 '내일 같이 자료를 고칠 계획이에요.',
 '만약 같이 자료를 고친다면요?',
 '친구가 자료를 같이 고쳤대요.',
 '저는 자료를 같이 고치지 않았어요.',
 '저는 음악을 같이 듣고 싶어요.',
 '같이 자료를 고칠까요?',
 '저는 자료가 좋아요.',
 '같이 자료를 고쳐요. 아니 지금은 작업을 취소할게요.',
])
def test_model_work_label_cannot_override_source_modality_or_task(text):
 s,b=scene(3);s.final_story.facts.pop('project_solution',None)
 a,_,_=run(s,b,text,activity(s,'WORK',text,'저도 자료의 글씨를 함께 수정했어요.'))
 assert not a.final_story.facts.get('project_solution')
 assert not transition_cues(s,a)


def test_model_cannot_forge_current_task_actor_or_quote():
 s,b=scene(3);s.final_story.facts.pop('project_solution',None)
 text='자료를 같이 손봐요.'
 for updates in ({'actor':'third_party'},{'evidence':'저는 자료를 수정했어요.'},{'mode':'FUTURE'}):
  p=activity(s,'WORK',text,'저도 자료를 함께 고칠게요.')
  p.discussion.activity=p.discussion.activity.model_copy(update=updates)
  a,_,_=run(s,b,text,p);assert not a.final_story.facts.get('project_solution')


def test_narration_atomic_replay_order_ownership_restart_and_legacy_messages(tmp_path):
 s,b=scene(3);s.final_story.facts.pop('project_solution',None)
 store=GameStore(tmp_path/'game.sqlite3');s,token=store.create_session(s)
 text='저는 자료를 함께 수정했어요.';reply='저도 글씨를 함께 수정했어요.'
 a,msg,mem=run(s,b,text,activity(s,'WORK',text,reply))
 req=TurnRequest(request_id='r6_work',expected_state_version=s.state_version,message=text)
 result=store.commit_turn(s.session_id,token,req,a,msg,mem)
 first=timeline(store,s.session_id,token)
 assert [e.kind for e in first.entries]==['PLAYER','CHARACTER','NARRATION']
 assert [m.speaker for m in result.messages]==['PLAYER','CHARACTER']
 assert len(store.list_messages(s.session_id,token))==2
 assert store.commit_turn(s.session_id,token,req,a,msg,mem)==result
 assert timeline(store,s.session_id,token)==first
 assert timeline(GameStore(store.path),s.session_id,token)==first
 tail=timeline(store,s.session_id,token,1)
 assert tail.next_before is not None
 previous=timeline(store,s.session_id,token,1,tail.next_before)
 assert tail.entries[0].kind=='NARRATION' and previous.entries[0].kind=='CHARACTER'
 with pytest.raises(AccessDenied):timeline(store,s.session_id,'other-session-token')
 with pytest.raises(RequestConflict):store.commit_turn(s.session_id,token,req.model_copy(update={'message':'changed'}),a,msg,mem)
 assert timeline(store,s.session_id,token)==first


def test_narration_does_not_infer_activity_or_relationship_from_dialogue():
 s,b=scene(3)
 after=s.model_copy(deep=True);after.state_version+=1
 assert transition_cues(s,after)==[]
 assert FinalGameState.model_validate(s.model_dump(exclude={'final_story':{'narration_mood'}})).final_story.narration_mood is None


def test_narration_write_failure_rolls_back_state_messages_and_receipt(tmp_path):
 import sqlite3
 s,b=scene(3);s.final_story.facts.pop('project_solution',None)
 store=GameStore(tmp_path/'atomic.sqlite3');s,token=store.create_session(s)
 text='저는 자료를 함께 수정했어요.'
 a,msg,mem=run(s,b,text,activity(s,'WORK',text,'저도 자료를 함께 수정했어요.'))
 req=TurnRequest(request_id='atomic',expected_state_version=0,message=text)
 with store.connection() as db:db.execute("CREATE TRIGGER reject_narration BEFORE INSERT ON story_narrations BEGIN SELECT RAISE(ABORT,'injected storage failure'); END")
 with pytest.raises(sqlite3.IntegrityError):store.commit_turn(s.session_id,token,req,a,msg,mem)
 assert store.get_state(s.session_id,token)==s
 assert store.list_messages(s.session_id,token)==[]
 assert timeline(store,s.session_id,token).entries==[]
 assert isinstance(store.prepare_turn(s.session_id,token,req),FinalGameState)


def test_timeline_is_an_explicit_additive_api(monkeypatch,tmp_path):
 from final_story_support import ApiPlay
 monkeypatch.setenv('DUOLINK_NARRATION','1')
 play=ApiPlay(tmp_path/'enabled')
 try:
  url='/api/sessions/'+play.sid+'/timeline'
  assert play.client.get(url,headers=play.headers).json()['entries']==[]
  assert play.client.get(url).status_code in {401,404}
  assert play.client.get(url,headers=play.headers,params={'limit':101}).status_code==422
 finally:play.close()
 monkeypatch.setenv('DUOLINK_NARRATION','0')
 play=ApiPlay(tmp_path/'disabled')
 try:assert play.client.get('/api/sessions/'+play.sid+'/timeline',headers=play.headers).status_code==404
 finally:play.close()



@pytest.mark.parametrize('reaction',['ACCEPT','NONE'])
def test_live_compound_introduction_keeps_greeting_name_and_public_career(reaction):
 from app.schemas.final_discussion import DiscussionProposal,EventMeaning,PersonalFact
 from final_story_support import proposal
 s,b=scene(0)
 text='네 맞아요! 안녕하세요. 저는 이도현이고 컴퓨터공학 전공이에요. 졸업하고 웹 개발자로 일하고 싶어요. 옆에 앉을게요.'
 p=proposal('EVENT',s.story.active_event_id,'good_impression',reply='반가워요. 저는 한서윤이에요.')
 p.character_reaction=reaction
 p.discussion=DiscussionProposal(action_evidence='네 맞아요! 안녕하세요.',event_progress=EventMeaning(event_id=s.story.active_event_id,outcome_id='good_impression',actor='player',evidence='네 맞아요! 안녕하세요.'),personal_facts=[
  PersonalFact(actor='player',category='name',value='이도현',attitude='DECLARE',evidence='저는 이도현이고 컴퓨터공학 전공이에요.'),
  PersonalFact(actor='player',category='career_goal',value='웹 개발자',attitude='DECLARE',evidence='졸업하고 웹 개발자로 일하고 싶어요.'),
 ])
 a,_,_=run(s,b,text,p)
 assert a.story.event_status[s.story.active_event_id]=='COMPLETED'
 assert a.final_story.known_profile['name']=='이도현'
 assert a.final_story.known_profile['career_goal']=='웹 개발자'


@pytest.mark.parametrize('answer',['네, 좋아요!','그래요, 같이 해보죠.','좋아요, 그렇게 같이 해요!'])
def test_delivered_joint_commitment_becomes_offer_then_system_executes_on_acceptance(answer):
 from app.schemas.game import StoredMessage
 s,b=scene(3);s.final_story.facts.pop('project_solution',None)
 text='사진과 지도를 같이 다듬고 싶어요.'
 reply='좋아요. 저는 지도 위치를 맞추면서 사진도 같이 다듬을게요.'
 a,_,_=run(s,b,text,activity(s,'OFFER_WORK',text,reply))
 assert not a.final_story.facts.get('project_solution')
 record=a.final_story.progression[s.story.active_event_id]
 assert record.awaiting=='WORK'
 h=[StoredMessage(message_id=1,turn_id=record.last_source,speaker='CHARACTER',character_id='character_01',content=reply,created_at='2026-12-07T00:00:00Z')]
 p=activity(a,'WORK',answer,'좋아요. 저는 지도 위치를 맞추고 사진을 같은 줄에 놓을게요.')
 z,_,_=run(a,b,answer,p,h)
 assert z.final_story.facts.get('project_solution')
 assert any('자료를 손보고' in line for line in transition_cues(a,z))
 assert z.story.active_event_id==a.story.active_event_id


def test_separate_invitation_question_is_not_discarded_by_unrelated_conditional_topic():
 from app.schemas.final_discussion import DiscussionProposal,MovementMeaning
 from final_story_support import proposal
 from app.services.final_resolver import resolve_final
 s,b=scene(2);s.scene.location_id='loc_classroom'
 text='캠퍼스 서비스라면 지도가 좋겠네요. 도서관에 같이 가서 사례를 살펴볼래요?'
 evidence='도서관에 같이 가서 사례를 살펴볼래요?'
 p=proposal('INVITE','loc_library',reply='좋아요. 함께 가요.',intent='INVITE')
 p.discussion=DiscussionProposal(action_evidence=evidence,movement=MovementMeaning(intent='INVITE',location_id='loc_library',evidence=evidence))
 assert resolve_final(s,b,text,p,[])['type']=='INVITE'
 assert resolve_final(s,b,'만약 '+text,p,[])['type']=='NONE'


def test_conditional_topic_comparison_with_separate_explicit_choice_is_stored():
 from app.schemas.final_discussion import DiscussionProposal,TopicTerm
 from app.services.final_discussion import apply_player
 s,b=scene(2)
 text='캠퍼스 서비스라면 건물 위치와 빈 강의실 지도가 좋겠네요. 이 주제로 해 봐요.'
 term=TopicTerm(value='건물 위치와 빈 강의실 지도',mode='PROPOSE',evidence=text)
 changes,_=apply_player(s,b,DiscussionProposal(topic=term),text,'choice','ACCEPT',[])
 assert 'topic' in changes and s.final_story.project.confirmed.topic==term.value
 other,_=scene(2)
 apply_player(other,b,DiscussionProposal(topic=term),'만약 '+text,'hyp','ACCEPT',[])
 assert other.final_story.project.confirmed.topic is None


@pytest.mark.parametrize('index',range(18))
def test_full_dynamic_schema_and_populated_story_fit_actual_provider_preflight(index):
 import json,httpx
 from test_openai_provider import provider,completed
 from app.services.final_context import build_messages,constrained_proposal
 from final_story_support import proposal
 from app.schemas.game import StoredMessage
 s,b=scene(index)
 s.final_story.known_profile={'name':'이도현','major':'컴퓨터공학','career_goal':'웹 개발자'}
 s.final_story.disclosure_sources={k:'public_source' for k in s.final_story.known_profile}
 s.final_story.project.confirmed.topic='건물 위치와 빈 강의실을 찾는 캠퍼스 지도'
 history=[StoredMessage(message_id=i+1,turn_id='past_'+str(i//2),speaker='PLAYER' if i%2==0 else 'CHARACTER',character_id=None if i%2==0 else 'character_01',content='현재 공개된 일상 대화와 취향을 이야기한다. '*8,created_at='2026-12-07T00:00:00Z') for i in range(24)]
 latest='지금 이 상황에서 함께 할 수 있는 일을 이야기해요.'
 calls=[]
 def handle(request):
  payload=json.loads(request.content);calls.append(payload)
  data=json.loads(payload['input'][1]['content'])
  assert data['latest_player_message']==latest
  assert data['player_known']['name']=='이도현'
  assert 'pending' in data and 'verified_evidence' in data
  return httpx.Response(200,json=completed(proposal(reply='지금 이야기부터 함께 이어가요.').model_dump()),request=request)
 p=provider(handle)
 assert p.context==16384
 messages=build_messages(s,b,latest,history,[],p.context,semantic=True,history_turns=12)
 p.generate(messages,constrained_proposal(messages))
 assert len(calls)==1


def test_activity_can_refer_to_a_delivered_task_without_repeating_its_nouns():
 from app.schemas.game import StoredMessage
 s,b=scene(3);s.final_story.facts.pop('project_solution',None)
 request='자료에서 어긋난 부분이 있네요. 같이 고칠 방향부터 잡아 봐요.'
 reply='발표 내용과 색상 구분을 맞추고 싶어요. 색상과 범례를 같이 정돈해 볼까요?'
 p=activity(s,'OFFER_WORK',request,reply,character='색상과 범례를 같이 정돈해 볼까요?')
 a,_,_=run(s,b,request,p)
 record=a.final_story.progression[s.story.active_event_id]
 assert record.awaiting=='WORK'
 history=[StoredMessage(message_id=1,turn_id=record.last_source,speaker='CHARACTER',character_id='character_01',content=reply,created_at='2026-12-07T00:00:00Z')]
 text='그 방향으로 같이 손봐요. 저는 색상 표시를 맞출게요.'
 response='좋아요, 같이 손봐요. 저는 범례를 아래쪽에 정리할게요.'
 z,_,_=run(a,b,text,activity(a,'WORK',text,response),history)
 assert z.final_story.facts.get('project_solution')
 assert z.story.active_event_id==a.story.active_event_id


@pytest.mark.parametrize('reaction',['ACCEPT','DECLINE'])
def test_selected_npc_own_role_pledge_does_not_require_duplicate_offer_annotation(reaction):
 from app.schemas.final_discussion import DiscussionProposal,RoleTerm
 from final_story_support import proposal
 s,b=scene(1);s.final_story.project.confirmed.roles={}
 text='제가 자료 조사를 맡고 서윤 씨가 발표를 맡는 걸로 해요.'
 p=proposal(reply='좋아요. 저는 발표를 맡을게요.',reaction=reaction)
 p.discussion=DiscussionProposal(roles=[RoleTerm(actor='player',task='research',mode='DECLARE',evidence=text),RoleTerm(actor='character',task='presentation',mode='PROPOSE',evidence=text)])
 a,_,_=run(s,b,text,p)
 if reaction=='ACCEPT':
  assert a.final_story.project.confirmed.roles=={'player':'research','character':'presentation'}
  assert a.story.event_status[s.story.active_event_id]=='COMPLETED'
 else:assert not a.final_story.project.confirmed.roles


@pytest.mark.parametrize('kind',['WORK','OFFER_WORK'])
def test_omitted_npc_we_and_repeated_model_offer_label_use_current_saved_offer(kind):
 from app.schemas.game import StoredMessage
 s,b=scene(3);s.final_story.facts.pop('project_solution',None)
 text='자료를 보고 같이 정돈해 봐요.'
 reply='두 장면을 나란히 배치하고 설명을 간결하게 정돈해 봐요.'
 a,_,_=run(s,b,text,activity(s,'OFFER_WORK',text,reply))
 record=a.final_story.progression[s.story.active_event_id]
 assert record.awaiting=='WORK' and not a.final_story.facts.get('project_solution')
 history=[StoredMessage(message_id=1,turn_id=record.last_source,speaker='CHARACTER',character_id='character_01',content=reply,created_at='2026-12-07T00:00:00Z')]
 answer='네, 좋아요. 그렇게 해요!'
 z,_,_=run(a,b,answer,activity(a,kind,answer,'좋아요. 제가 두 장면을 나란히 배치할게요.'),history)
 assert z.final_story.facts.get('project_solution')
 assert z.state_version==a.state_version+1
 assert z.story.active_event_id==a.story.active_event_id


def test_directed_solo_instruction_is_not_a_joint_offer():
 s,b=scene(3);s.final_story.facts.pop('project_solution',None)
 text='자료를 같이 정리해 봐요.'
 a,_,_=run(s,b,text,activity(s,'OFFER_WORK',text,'지훈 씨 혼자 자료를 정리해 보세요.'))
 assert a.final_story.progression[s.story.active_event_id].awaiting is None
 assert not a.final_story.facts.get('project_solution')


def test_pure_current_route_lookup_has_no_model_action_score_or_memory_effect():
 from test_final_r5 import OfflineProvider,request
 from final_story_support import proposal
 from app.services.final_turn import FinalTurnProcessor
 from app.services.final_guidance import event_route
 s,b=scene(4);s.scene.location_id='loc_cafe'
 provider=OfflineProvider(proposal())
 a,reply,memory=FinalTurnProcessor(provider).process(s,request(s,'강의실로 어떻게 가면 좋을까요?'),b,[],[])
 assert provider.calls==[] and memory==[]
 assert a.state_version==s.state_version+1
 assert a.final_story==s.final_story and a.relationships==s.relationships and a.story==s.story and a.scene==s.scene
 assert '강의실' in reply.content and '도착' not in reply.content
 event=next(e for e in b.events if e.event_id==s.story.active_event_id)
 route=event_route(s,b,event)
 assert len(route)==2
 assert all(step.name in reply.content for step in route)
 prior=s.scene.location_id
 for step in route:
  assert step.location_id in next(p for p in b.locations if p.location_id==prior).neighbors
  assert s.final_story.chapter in b.final_policy.places[step.location_id].chapters
  prior=step.location_id
 assert prior in event.allowed_locations


def test_mixed_invitation_and_route_query_keeps_normal_processing():
 from test_final_r5 import OfflineProvider,request
 from final_story_support import proposal
 from app.services.final_turn import FinalTurnProcessor
 s,b=scene(4);s.scene.location_id='loc_library'
 provider=OfflineProvider(proposal(reply='지금은 도서관에서 이야기하고 있어요.'))
 a,_,_=FinalTurnProcessor(provider).process(s,request(s,'같이 강의실에 갈래요? 어떻게 가면 좋을까요?'),b,[],[])
 assert len(provider.calls)==1 and a.scene.location_id==s.scene.location_id


def test_presentation_description_distinguishes_participation_from_current_presence():
 from app.services.final_guidance import event_situation
 s,b=scene(4);eid=s.story.active_event_id
 s.final_story.progression[eid].phase='PERFORMING'
 event=next(e for e in b.events if e.event_id==eid)
 s.scene.location_id='loc_cafe'
 assert '장소를 벗어나' in event_situation(s,event,b)
 s.scene.location_id='loc_classroom';s.final_story.progression[eid].deferred=True
 assert '잠시 쉬어' in event_situation(s,event,b)


def test_refused_current_work_offer_cannot_be_consumed_by_later_short_acceptance():
 from app.schemas.game import StoredMessage
 s,b=scene(3);s.final_story.facts.pop('project_solution',None)
 text='자료를 같이 정돈해 봐요.';reply='좋아요. 같이 자료를 정돈해 볼까요?'
 a,_,_=run(s,b,text,activity(s,'OFFER_WORK',text,reply))
 declined,_,_=run(a,b,'싫어요.',activity(a,'DEFER','싫어요.','괜찮아요. 잠깐 쉬어요.',reaction='DECLINE'))
 record=declined.final_story.progression[s.story.active_event_id]
 assert record.deferred and record.awaiting is None
 h=[StoredMessage(message_id=1,turn_id='r5_1',speaker='CHARACTER',character_id='character_01',content='괜찮아요. 잠깐 쉬어요.',created_at='2026-12-07T00:00:00Z')]
 z,_,_=run(declined,b,'네, 좋아요.',activity(declined,'WORK','네, 좋아요.','함께 자료를 수정할게요.'),h)
 assert not z.final_story.facts.get('project_solution')


def offer_fixture():
 from app.schemas.final_discussion import SavedOffer
 from app.schemas.game import StoredMessage
 s,b=scene(2)
 o=SavedOffer(offer_id='topic-source',kind='topic',source_request_id='topic-turn',topic='캠퍼스 안내 웹사이트')
 s.final_story.discussion.offers=[o]
 s.final_story.discussion.last_offer_request_id='topic-turn'
 h=[StoredMessage(message_id=10,turn_id='later-turn',speaker='CHARACTER',character_id='character_01',content='도서관에 도착했네요.',created_at='test')]
 return s,b,o,h


def test_named_topic_acceptance_retains_exact_object_after_unrelated_arrival():
 from app.schemas.final_discussion import OfferReference
 from app.services.final_discussion import reference_offer
 s,b,o,h=offer_fixture()
 text='캠퍼스 안내 웹사이트로 해요. 찾아본 사례를 함께 비교해 봐요.'
 ref=OfferReference(offer_id=o.offer_id,kind='topic',intent='ACCEPT',evidence='캠퍼스 안내 웹사이트로 해요.')
 found,reason=reference_offer(s,ref,text,h,b)
 assert found==o and reason=='referenced_offer'


@pytest.mark.parametrize('text',[
 '좋아요.', '발표 내용이 좋아요.', '만약 캠퍼스 안내 웹사이트로 해요.',
 '캠퍼스 안내 웹사이트로 할까요?', '친구가 캠퍼스 안내 웹사이트로 하자고 했어요.',
 '캠퍼스 안내 웹사이트로 하지 않아요.', '캠퍼스 안내 웹사이트 말고 다른 주제로 해요.',
 '학교 축제 웹사이트로 해요.',
])
def test_guessed_model_reference_cannot_accept_old_or_different_offer(text):
 from app.schemas.final_discussion import OfferReference
 from app.services.final_discussion import reference_offer
 s,b,o,h=offer_fixture()
 ref=OfferReference(offer_id=o.offer_id,kind='topic',intent='ACCEPT',evidence=text)
 assert reference_offer(s,ref,text,h,b)[0] is None


def test_named_entity_mismatch_and_competing_offers_remain_ambiguous():
 from app.schemas.final_discussion import OfferReference,SavedOffer
 from app.schemas.game import StoredMessage
 from app.services.final_discussion import reference_offer
 s,b,o,h=offer_fixture()
 other=SavedOffer(offer_id='other',kind='topic',source_request_id='topic-turn',topic='대중교통 안내')
 s.final_story.discussion.offers.append(other)
 h[-1]=h[-1].model_copy(update={'turn_id':'topic-turn'})
 text='캠퍼스 안내 웹사이트로 해요.'
 wrong=OfferReference(offer_id=other.offer_id,kind='topic',intent='ACCEPT',evidence=text)
 assert reference_offer(s,wrong,text,h,b)[0] is None
 bare=OfferReference(kind='topic',intent='ACCEPT',evidence='좋아요.')
 assert reference_offer(s,bare,'좋아요.',h,b)[0] is None


@pytest.mark.parametrize('text,valid',[
 ('내일 오후 2시 좋아요.',True),('내일 오후 3시 좋아요.',False),
 ('내일 오후 2시 말고 3시 좋아요.',False),('모레 오후 2시 좋아요.',False),
])
def test_named_calendar_acceptance_checks_slots_and_corrections(text,valid):
 from app.schemas.final_discussion import Appointment,SavedOffer
 from app.services.final_offer_evidence import named_acceptance
 s,b,_,_=offer_fixture()
 a=Appointment(appointment_id='meeting',proposer='character',anchor_day=s.final_story.day,day=s.final_story.day+1,minute=840,location_id='loc_library')
 s.final_story.discussion.appointments=[a]
 o=SavedOffer(offer_id='offer',kind='meeting',source_request_id='before',appointment_id=a.appointment_id)
 assert named_acceptance(s,o,text,text,b)==valid


@pytest.mark.parametrize('text,committed',[
 ('제가 자료를 찾고 서윤 씨가 발표하는 걸로 나누죠.',True),
 ('제가 자료를 찾고 서윤 씨가 발표하면 좋겠어요.',False),
 ('제가 자료를 찾고 서윤 씨가 발표하는 걸로 나눌까요?',False),
])
def test_delivered_npc_pledge_checks_actual_player_self_assignment_not_model_label(text,committed):
 from app.schemas.final_discussion import DiscussionProposal,RoleTerm
 from app.services.final_discussion import commit_delivered_role
 s,b=scene(1)
 s.final_story.project.confirmed.roles={}
 s.final_story.discussion.role_commitments={}
 s.final_story.project.proposed_roles={'player':'research','character':'presentation'}
 p=DiscussionProposal(roles=[RoleTerm(actor='player',task='research',mode='PROPOSE',evidence=text)])
 result=commit_delivered_role(s,'좋아요. 저는 발표를 맡을게요.','source',p,text)
 assert ('roles' in result)==committed
 assert bool(s.final_story.project.confirmed.roles)==committed


def test_grounded_project_answers_do_not_replace_current_assertions_or_introduction():
 from app.services.final_guidance import project_answer
 s,b=scene(1)
 assert project_answer(s,'네, 3조 맞아요. 안녕하세요! 저는 지훈이에요.') is None
 s.final_story.project.confirmed.topic='지도 디자인'
 assert project_answer(s,'지도 디자인의 사례를 조사했고 이 흐름으로 준비 내용을 정리하면 좋겠어요.') is None
 assert '3조' in project_answer(s,'저희가 같은 조 맞나요?')


@pytest.mark.parametrize('include_observation',[False,True])
def test_original_live_multiclause_visual_request_executes_only_independent_joint_work(include_observation):
 s,b=scene(3);s.final_story.facts.pop('project_solution',None)
 text='색깔이 너무 많아 중요한 정보가 안 보이네요. 빈 강의실은 초록색, 사용 중인 곳은 회색으로 통일하고 설명도 짧게 묶으면 어때요? 같이 화면을 정돈해 봐요.'
 reply='좋아요, 그 색상으로 통일하고 설명도 함께 줄여 봐요. 색만으로 구분하기 어렵지 않게 상태 표시도 넣으면 좋겠어요.'
 p=activity(s,'WORK',text,reply)
 p.discussion.activity.evidence=text if include_observation else text.split('. ',1)[1]
 p.discussion.activity.character_evidence=reply.split('. ',1)[0]+'.'
 a,_,_=run(s,b,text,p)
 assert a.final_story.facts.get('project_solution')
 assert a.story.active_event_id==s.story.active_event_id
 assert a.final_story.reward_ledger==s.final_story.reward_ledger
 negative=text.replace('같이 화면을 정돈해 봐요.','같이 화면을 정돈하는 건 싫어요.')
 z,_,_=run(s,b,negative,activity(s,'WORK',negative,reply))
 assert not z.final_story.facts.get('project_solution')


@pytest.mark.parametrize('mutation',['actual','hypothesis','third_party','question_only','no_mutual_response'])
def test_actual_values_disclosure_is_not_lost_behind_followup_question(mutation):
 from final_story_support import proposal
 from app.schemas.final_discussion import DiscussionProposal,EventMeaning
 s,b=scene(6);eid=s.story.active_event_id
 text='저는 서로의 일을 존중하면서 솔직하게 마음을 나눌 수 있는 사람이 좋아요. 함께 있어도 편하고요. 서윤 씨랑은 그런 느낌이 들어서 제 마음을 솔직히 얘기하고 싶어요. 서윤 씨는 어때요?'
 reply='나도 서로의 일을 존중하고 편하게 속마음을 나눌 수 있는 사람이 좋아. 지훈 씨를 더 알아가고 싶어.'
 if mutation=='hypothesis':text='만약 '+text
 if mutation=='third_party':text='친구가 '+text+'라고 말했어요.'
 if mutation=='question_only':text='저는 어떤 사람이 좋을까요? 서윤 씨는 어때요?'
 if mutation=='no_mutual_response':reply='아직 그런 이야기는 하고 싶지 않아.'
 p=proposal(kind='EVENT',target=eid,outcome='shared',reaction='ACCEPT',reply=reply)
 p.discussion=DiscussionProposal(action_evidence=text.split('. ')[-1],event_progress=EventMeaning(event_id=eid,outcome_id='shared',actor='shared',evidence=text))
 a,_,_=run(s,b,text,p)
 assert (a.story.event_status[eid]=='COMPLETED')==(mutation=='actual')
 assert a.relationships[s.scene.character_id].status!='DATING'


@pytest.mark.parametrize('annotated',[True,False])
def test_mixed_actual_emotion_and_negative_ideal_do_not_erase_own_positive_view(annotated):
 from final_story_support import proposal
 from app.schemas.final_discussion import DiscussionProposal,EventMeaning
 s,b=scene(6);eid=s.story.active_event_id
 text='나도 너와 함께 있으면 편안해. 서로 자기 일을 존중하면서 마음을 숨기지 않는 관계가 나한테 중요해. 이렇게 솔직히 이야기해 줘서 고마워.'
 reply='나도 솔직하게 이야기할 수 있어서 기뻐. 서로의 일을 응원하면서 천천히 더 알아가면 좋겠다.'
 evidence=text.rsplit('. ',1)[0]+'.'
 p=proposal(kind='EVENT',target=eid,outcome='shared',reply=reply,intent='SHARE_FEELINGS')
 if annotated:p.discussion=DiscussionProposal(action_evidence=evidence,event_progress=EventMeaning(event_id=eid,outcome_id='shared',actor='shared',evidence=evidence))
 a,_,_=run(s,b,text,p)
 assert a.story.event_status[eid]=='COMPLETED'
 assert a.relationships[s.scene.character_id].status!='DATING'


@pytest.mark.parametrize('text,accepted',[
 ('서로의 진로와 일정을 응원하면서 우리 시간을 함께 찾아가자.',True),
 ('나는 네 진로를 지지할게.',True),('우리 서로의 선택을 존중하며 지내자.',True),
 ('만약 서로의 진로를 응원한다면?',False),('네가 내 진로를 응원해 줘.',False),
 ('친구가 서로의 진로를 응원하라고 했어요.',False),('네 진로는 응원하지 않아.',False),
])
def test_career_respect_commitment_is_distinct_from_marriage_and_conditional_request(text,accepted):
 from final_story_support import proposal
 from app.schemas.final_discussion import DiscussionProposal,EventMeaning
 from app.services.final_resolver import resolve_final
 s,b=scene(9);eid=s.story.active_event_id
 p=proposal(kind='EVENT',target=eid,outcome='respectful',reply='나도 서로의 일을 응원하고 존중할게.')
 p.discussion=DiscussionProposal(action_evidence=text,event_progress=EventMeaning(event_id=eid,outcome_id='respectful',actor='shared',evidence=text))
 result=resolve_final(s,b,text,p,[])
 assert (result['type']=='EVENT')==accepted
 assert result['type']!='AGREE_FUTURE'


def test_informal_first_person_major_is_stored_without_private_profile_access():
 from app.schemas.final_discussion import PersonalFact
 from app.services.final_personal import valid_fact
 text='내 전공은 컴퓨터공학이고, 졸업하면 웹 개발자로 일하고 싶어.'
 f=PersonalFact(actor='player',category='major',value='컴퓨터공학',attitude='DECLARE',evidence=text)
 assert valid_fact(text,f)
 assert not valid_fact('친구가 '+text+'라고 말했어.',f)


@pytest.mark.parametrize('variant',['mutual','anaphoric','assent','explicit_assent','assent_then_decline','acknowledgment','summary_quote','missing_annotation','question_only','one_sided','misconduct','quoted','hypothetical','forged_quote'])
def test_current_relationship_schedule_agreement_requires_both_actual_commitments(variant):
 from final_story_support import proposal
 from app.schemas.final_discussion import DiscussionProposal,EventMeaning
 from app.services.final_resolver import resolve_final
 s,b=scene(10);eid=s.story.active_event_id
 text='바쁜 날에는 미리 일정을 알려주고, 둘 다 여유 있는 날에 만나면 어떨까? 네 일을 존중해. 연락이 늦어도 먼저 이유를 듣고 이야기할게. 서로 무리하지 않는 방법으로 맞춰 가자.'
 reply='응, 나도 그렇게 하고 싶어. 나도 바쁠 땐 미리 말하고, 연락이 늦어지면 서로 이유를 듣고 이야기하자.'
 if variant=='question_only':text='여유 있는 날에 만나면 어떨까?'
 if variant=='one_sided':reply='아직은 이 계획에 동의하기 어려워.'
 if variant=='misconduct':s.final_story.faults=['unrepaired-source'];s.final_story.apologized=[];s.final_story.facts['improved']=False
 if variant=='quoted':text='친구가 '+text+'라고 말했어.'
 if variant=='hypothetical':text='만약 '+text
 if variant=='anaphoric':reply='응, 나도 그렇게 할게. 서로의 일을 존중하면서 무리하지 않는 방식으로 맞춰 가자.'
 if variant=='assent':reply='좋아, 지훈아. 서로 부담을 덜면서도 믿고 기다릴 수 있을 것 같아서 마음이 놓여.'
 if variant=='explicit_assent':
  text='우리 바쁠 때는 미리 일정을 말하고, 연락이 늦으면 이유부터 듣기로 하자. 나도 네 일을 배려하며 약속을 지킬게. 이렇게 서로 괜찮은 방법으로 맞춰 가는 거 동의해?'
  reply='응, 동의해. 나도 지훈이 일을 배려하고 약속을 지키면서 서로 믿고 맞춰 갈게.'
 if variant=='assent_then_decline':reply='좋아. 그렇지만 지금 그 계획에 동의하기는 어려워.'
 if variant=='acknowledgment':reply='알겠어. 네가 어떤 생각인지 들었어.'
 p=proposal(kind='EVENT',target=eid,outcome='mutual_agreement',reply=reply,intent='RESOLVE_CONFLICT')
 p.discussion=DiscussionProposal(action_evidence='서로 무리하지 않는 방법으로 맞춰 가자.' if variant not in {'question_only'} else text,event_progress=EventMeaning(event_id=eid,outcome_id='mutual_agreement',actor='shared',evidence=text))
 if variant=='summary_quote':p.discussion.event_progress.evidence='서로 무리하지 않는 방법으로 맞춰 가자.'
 if variant=='forged_quote':p.discussion.event_progress.evidence='원본에 없는 협의'
 if variant=='missing_annotation':p.discussion=None
 result=resolve_final(s,b,text,p,[])
 assert (result['type']=='EVENT')==(variant in {'mutual','anaphoric','assent','explicit_assent','summary_quote','missing_annotation'})
 assert result['type'] not in {'CONFESS','PROPOSE','AGREE_FUTURE'}


@pytest.mark.parametrize('text,progress',[
 ('우리 새로운 직장 생활을 서로 응원하면서 적응해 가자. 나는 네 선택을 지지해.',True),
 ('우리 서로의 새 생활을 함께 지지하자.',True),
 ('우리 새로운 직장 생활을 서로 응원하면서 적응해 가자. 나는 네 선택을 지지해. 힘든 날에도 혼자 고민하지 않아도 돼.',True),
 ('우리 새로운 직장 생활을 서로 응원하자. 하지만 응원하지 않을래.',False),
 ('만약 우리 새로운 직장 생활을 서로 응원한다면?',False),
 ('우리 새로운 직장 생활은 응원하지 않을래.',False),
 ('네가 내 직장 생활을 응원해 줘.',False),
 ('나는 네가 자기 속도로 적응하도록 응원해.',False),
])
def test_current_authored_new_life_scene_does_not_depend_on_event_vs_social_label(text,progress):
 from final_story_support import proposal
 s,b=scene(14)
 p=proposal(kind='SOCIAL',target=s.scene.character_id,social='support_career',reply='나도 지훈이의 새로운 직장 생활을 응원해.')
 before=s.final_story.reward_ledger.copy()
 a,_,_=run(s,b,text,p)
 assert (a.story.event_status[s.story.active_event_id]=='COMPLETED')==progress
 if progress:
  assert len(a.final_story.reward_ledger)==len(before)+1
  assert a.story.active_event_id!=s.story.active_event_id


def test_late_scene_location_requirement_is_public_and_cannot_be_bypassed():
 from app.services.final_guidance import event_situation
 from final_story_support import proposal
 s,b=scene(14);s.scene.location_id='loc_campus'
 event=next(e for e in b.events if e.event_id==s.story.active_event_id)
 text=event_situation(s,event,b)
 assert '이 활동은' in text and '이동은 따로 합의' in text
 assert any(p.name in text for p in b.locations if p.location_id in event.allowed_locations)
 a,_,_=run(s,b,'우리 새로운 직장 생활을 서로 응원하며 적응해 가자.',proposal(kind='EVENT',target=event.event_id,outcome=b.final_policy.events[event.event_id].positive))
 assert a.story.event_status[event.event_id]!='COMPLETED' and a.scene.location_id=='loc_campus'


@pytest.mark.parametrize('text,yes',[
 ('그래, 우리 함께한 기념일을 축하하자. 사소한 일도 나누면서 여기까지 와서 고마워. 오늘은 함께 웃으며 보내고 싶어.',True),
 ('오늘 우리 기념일을 축하해.',True),('우리 기념일은 축하하지 않을래.',False),
 ('만약 우리 기념일을 축하한다면?',False),('친구가 우리 기념일을 축하하자고 했어.',False),
])
@pytest.mark.parametrize('annotated',[True,False])
@pytest.mark.parametrize('reply',['나도 고마워. 오늘은 우리 기념일을 함께 웃으면서 보내자.','나도 지훈이랑 함께한 시간들이 소중해. 우리 같이 발표 자료를 고쳤던 때도 생각나.'])
def test_actual_anniversary_celebration_with_followup_wish_is_current_scene(text,yes,annotated,reply):
 from final_story_support import proposal
 from app.schemas.final_discussion import DiscussionProposal,EventMeaning
 s,b=scene(15);eid=s.story.active_event_id
 p=proposal(kind='EVENT',target=eid,outcome='meaningful',reply=reply)
 if annotated:p.discussion=DiscussionProposal(action_evidence=text,event_progress=EventMeaning(event_id=eid,outcome_id='meaningful',actor='shared',evidence=text))
 a,_,_=run(s,b,text,p)
 assert (a.story.event_status[eid]=='COMPLETED')==yes


@pytest.mark.parametrize('text,yes',[
 ('처음 만난 강의실에서부터 여기까지 너와 함께한 시간이 정말 소중해. 우리가 약속한 미래를 이제 함께 살아가고 싶어. 서윤아, 나와 결혼해 줄래?',True),
 ('서윤 씨, 저와 결혼해 주실래요?',True),
 ('만약 서윤아, 나와 결혼해 줄래?',False),
 ('친구가 서윤아, 나와 결혼해 줄래?라고 했어.',False),
 ('서윤아, 나와 결혼하지 말자.',False),
])
def test_vocative_does_not_hide_direct_proposal_or_bypass_critical_source_guards(text,yes):
 from app.services.final_evidence import relationship_span
 assert bool(relationship_span('PROPOSE',text))==yes


def test_unapproved_bare_marriage_acceptance_never_passes_dialogue_boundary():
 from app.services.final_turn import dialogue_valid
 s,b=scene(17);s.relationships[s.scene.character_id].status='DATING'
 s.final_story.known_profile['name']='박지훈'
 d={'action':'NONE','raw_action':'PROPOSE','approved':False,'reason':'action_evidence_mismatch'}
 assert not dialogue_valid('응, 지훈아. 나도 너와 함께 살아가고 싶어, 결혼하자.',s,d,'조건을 확인해요.',[],latest='미래가 궁금해.')


def test_original_live_presentation_content_is_not_a_design_role_reassignment():
 from app.services.final_project import project_reply_valid,role_evidence
 s,b=scene(4)
 text='조사한 사례를 화면에 띄우고 질문에 답할게요. 준비한 자료로 같이 발표를 시작해요.'
 reply='좋아, 같이 발표 시작하자. 내가 먼저 캠퍼스 안내 디자인의 주제와 방향을 설명할게.'
 assert role_evidence(reply,character_speaking=True)=={}
 assert project_reply_valid(s,reply)
 a,_,_=run(s,b,text,activity(s,'PARTICIPATE',text,reply))
 assert a.final_story.progression[s.story.active_event_id].phase=='PERFORMING'
 assert a.story.event_status[s.story.active_event_id]!='COMPLETED'
 assert not project_reply_valid(s,'나는 자료 조사를 담당할게.')


@pytest.mark.parametrize('annotated',[True,False])
@pytest.mark.parametrize('reaction',['ACCEPT','NONE'])
@pytest.mark.parametrize('text,yes',[
 ('디자인 회사 합격 정말 축하해! 네 노력이 좋은 결과로 이어져서 나도 기뻐. 앞으로도 네가 원하는 일을 하는 걸 응원할게.',True),
 ('디자인 회사 합격을 축하해.',True),
 ('디자인 회사 합격하면 축하할게.',False),('만약 회사에 합격한다면 축하해.',False),
 ('친구가 디자인 회사 합격을 축하해 달라고 했어.',False),('회사 합격은 축하하지 않을래.',False),
])
def test_authored_job_news_acknowledgment_is_not_a_bilateral_consent_request(text,yes,reaction,annotated):
 from final_story_support import proposal
 from app.schemas.final_discussion import DiscussionProposal,EventMeaning
 s,b=scene(8);eid=s.story.active_event_id
 p=proposal(kind='EVENT',target=eid,outcome='supported',reaction=reaction,reply='고마워. 네가 함께 기뻐해 줘서 든든해.')
 if annotated:p.discussion=DiscussionProposal(event_progress=EventMeaning(event_id=eid,outcome_id='supported',actor='player',evidence=text))
 a,_,_=run(s,b,text,p)
 assert (a.story.event_status[eid]=='COMPLETED')==yes


@pytest.mark.parametrize('performed',[True,False])
@pytest.mark.parametrize('variant',['actual','missing_work','future','refusal','remote'])
def test_executed_work_review_accepts_actual_confirmation_not_just_model_stance(performed,variant):
 s,b=scene(3);eid=s.story.active_event_id
 s.final_story.facts['project_solution']=True;s.final_story.progression[eid].phase='WORKING'
 text='함께 수정한 내용을 검토했으니 이 자료로 발표할 준비가 됐네요.' if performed else '함께 수정한 자료를 확인했어요. 글씨와 배치가 잘 맞고 설명도 선명하네요. 이 자료로 발표 준비를 마무리해요.'
 reply='네, 함께 확인했으니 한결 마음이 놓여요.' if performed else '좋아요, 이 자료로 발표 준비를 마무리해요.'
 if variant=='missing_work':s.final_story.facts.pop('project_solution')
 if variant=='future':text='내일 '+text
 if variant=='refusal':reply='아직 그 자료에 동의할 수 없어요.'
 if variant=='remote':s.final_story.remote=True
 p=activity(s,'REVIEW',text,reply,reaction='NONE' if performed else 'ACCEPT')
 p.discussion.activity.actor='shared';p.discussion.activity.mode='PERFORMED' if performed else 'CURRENT'
 a,_,_=run(s,b,text,p)
 assert (a.story.event_status[eid]=='COMPLETED')==(variant=='actual')
 assert a.relationships[s.scene.character_id].status!='DATING'


@pytest.mark.parametrize('text,reply',[
 ('조사한 사례를 화면에 띄우고 질문에 답할게요. 준비한 자료로 같이 발표를 시작해요.','좋아, 같이 시작하자. 내가 먼저 캠퍼스 안내 디자인의 주제와 방향을 설명할게.'),
 ('자료를 설명하면서 질문에 답할게요. 서윤 씨와 함께 발표를 진행해요.','좋아, 같이 발표하자. 나는 캠퍼스 안내 디자인의 방향을 이어서 설명할게.'),
 ('우리 준비한 자료로 발표해요.','좋아요. 같이 발표하죠.'),
])
def test_current_presentation_uses_source_bound_cooperation_not_a_second_verb_list(text,reply):
 s,b=scene(4);eid=s.story.active_event_id
 a,_,_=run(s,b,text,activity(s,'PARTICIPATE',text,reply))
 assert a.final_story.progression[eid].phase=='PERFORMING'
 assert a.story.event_status[eid]=='ACTIVE'
 assert a.final_story.reward_ledger==s.final_story.reward_ledger
 assert a.final_story.progression[eid].player_sources


@pytest.mark.parametrize('text,reply',[
 ('내일 같이 발표를 시작해요.','좋아요. 같이 발표하죠.'),
 ('만약 같이 발표를 한다면요?','좋아요. 같이 발표하죠.'),
 ('친구가 같이 발표를 시작했어요.','좋아요. 같이 발표하죠.'),
 ('같이 발표하지 않을래요.','좋아요. 같이 발표하죠.'),
 ('자료가 좋아 보이네요.','좋아요. 같이 발표하죠.'),
 ('우리 같이 발표해요.','싫어요. 저는 발표하지 않을래요.'),
])
def test_presentation_participation_cannot_be_invented_from_plans_or_presence(text,reply):
 s,b=scene(4);eid=s.story.active_event_id
 a,_,_=run(s,b,text,activity(s,'PARTICIPATE',text,reply))
 assert a.final_story.progression[eid].phase!='PERFORMING'
 assert a.story.event_status[eid]=='ACTIVE'
 assert a.final_story.reward_ledger==s.final_story.reward_ledger


def test_recommendation_context_exposes_only_current_legal_places_and_permissions(tmp_path):
 import json
 from test_final_r3 import Play,LINES
 from app.services.final_suggestions import SuggestionService,SuggestionText,SuggestionRequest
 f=Play(tmp_path/'recommendation_context')
 try:
  class Provider:
   def generate(self,messages,response_model=None):
    context=json.loads(messages[-1]['content'])
    # The initial policy permits campus, not the later chapter's library/cafe.
    assert set(context['currently_available_places'])=={'강의실','캠퍼스'}
    assert context['relationship_proposals_available']=={'confession':False,'proposal':False}
    assert '설정만의이름' not in json.dumps(context,ensure_ascii=False)
    return SuggestionText(lines=LINES)
  before=f.state().model_dump()
  SuggestionService().get(f.client.app.state.game_store,f.client.app.state.scenarios,Provider(),f.sid,f.token,SuggestionRequest(request_id='context',expected_state_version=0))
  assert f.state().model_dump()==before
 finally:f.close()


@pytest.mark.parametrize('raw_action',['NONE','EVENT'])
def test_selected_review_can_verify_same_current_event_after_initial_evidence_rejection(raw_action):
 from app.schemas.final_state import FinalAction
 s,b=scene(3);eid=s.story.active_event_id
 text='자료의 글씨 크기와 사진 배치가 잘 맞지 않네요. 같이 화면을 정돈해 봐요.'
 a,_,_=run(s,b,text,activity(s,'WORK',text,'좋아요, 같이 정돈해 봐요. 글씨 크기를 통일해요.'))
 assert a.final_story.facts['project_solution']
 text='함께 수정한 자료를 확인했어요. 글씨와 배치가 잘 맞고 설명도 선명하네요. 이 자료로 발표 준비를 마무리해요.'
 p=activity(a,'REVIEW',text,'좋아요, 이 자료로 발표 준비를 마무리해요. 제가 발표할 때 설명이 자연스럽게 이어지는지 살펴볼게요.')
 p=p.model_copy(update={'action':FinalAction(type=raw_action,target_id=eid if raw_action=='EVENT' else None),'event_outcome':'supported'})
 z,_,_=run(a,b,text,p)
 assert z.story.event_results[eid]=='supported'
 assert z.final_story.reward_ledger.count(eid+':supported')==1


def test_selected_review_does_not_retarget_another_model_event():
 from app.schemas.final_state import FinalAction
 s,b=scene(3);eid=s.story.active_event_id
 s.final_story.facts['project_solution']=True;s.final_story.progression[eid].phase='WORKING'
 text='함께 수정한 자료를 확인했어요. 이 자료로 발표 준비를 마무리해요.'
 p=activity(s,'REVIEW',text,'좋아요, 이 자료로 발표 준비를 마무리해요.')
 p=p.model_copy(update={'action':FinalAction(type='EVENT',target_id='event_05_presentation'),'event_outcome':'supported'})
 z,_,_=run(s,b,text,p)
 assert eid not in z.story.event_results
 assert z.final_story.reward_ledger==s.final_story.reward_ledger


@pytest.mark.parametrize('action_span',['이 자료로 발표 준비를 마무리해요.',None])
def test_review_retains_full_original_source_when_action_quote_is_another_clause(action_span):
 from app.schemas.final_state import FinalAction
 from app.schemas.final_discussion import EventMeaning
 s,b=scene(3);eid=s.story.active_event_id
 s.final_story.facts['project_solution']=True;s.final_story.progression[eid].phase='WORKING'
 text='함께 수정한 자료를 확인했어요. 글씨와 배치가 잘 맞고 설명도 선명하네요. 이 자료로 발표 준비를 마무리해요.'
 reply='좋아요, 수정한 자료로 함께 발표 준비를 마무리해요. 저는 발표 흐름을 살펴볼게요.'
 p=activity(s,'REVIEW',text,reply)
 p.discussion.activity.evidence='함께 수정한 자료를 확인했어요. 글씨와 배치가 잘 맞고 설명도 선명하네요.'
 p.discussion.activity.character_evidence='좋아요, 수정한 자료로 함께 발표 준비를 마무리해요.'
 p.discussion.action_evidence=action_span
 p.discussion.event_progress=EventMeaning(event_id=eid,outcome_id='supported',actor='shared',evidence='이 자료로 발표 준비를 마무리해요.')
 p=p.model_copy(update={'action':FinalAction(type='EVENT',target_id=eid),'event_outcome':'supported'})
 z,_,_=run(s,b,text,p)
 assert z.story.event_results[eid]=='supported'
 assert z.final_story.reward_ledger.count(eid+':supported')==1


@pytest.mark.parametrize('reply,completed',[
 ('저도 같이 확인하니 마음이 놓여요. 네, 이 수정본으로 발표 준비를 마무리해요.',True),
 ('저도 같이 확인하니 마음이 놓여요. 하지만 아직 문제가 있어 준비가 안 됐어요.',False),
 ('저도 같이 확인하니 마음이 놓여요. 내일 발표 준비를 마무리해요.',False),
 ('저도 같이 확인하니 마음이 놓여요. 발표 준비를 마무리할까요?',False),
])
def test_review_corresponding_independent_npc_clause_not_only_optional_quote(reply,completed):
 s,b=scene(3);eid=s.story.active_event_id
 s.final_story.facts['project_solution']=True;s.final_story.progression[eid].phase='WORKING'
 text='조금 떨어져서 같이 확인해 보니 이제 제목도 잘 읽히고 사진과 화살표가 잘 맞네요. 이 수정본으로 준비 마무리하면 되겠어요. 덕분에 마음이 놓여요.'
 p=activity(s,'REVIEW',text,reply)
 p.discussion.activity.character_evidence=reply.split('. ')[0]+'.'
 a,_,_=run(s,b,text,p)
 assert (a.story.event_status[eid]=='COMPLETED')==completed
 if completed:assert a.final_story.reward_ledger.count(eid+':supported')==1
 else:assert a.final_story.reward_ledger==s.final_story.reward_ledger


@pytest.mark.parametrize('phase',['INTRODUCED','WORKING'])
def test_direct_event_cannot_bypass_presentation_participation(phase):
 from app.services.final_director import FinalDirector
 from final_story_support import proposal
 s,b=scene(4);eid=s.story.active_event_id;s.final_story.progression[eid].phase=phase
 text='사례 비교를 설명하고 질문에도 답했어요. 우리 발표가 잘 끝났네요.'
 p=proposal('EVENT',eid,'successful',reply='발표를 잘 마쳤네요. 자료 설명이 잘 전달됐어요.')
 a,_=FinalDirector().apply(s,TurnRequest(request_id='no_performance',expected_state_version=s.state_version,message=text),b,p)
 assert a.story.active_event_id==eid and eid not in a.story.event_results
 assert a.final_story.reward_ledger==s.final_story.reward_ledger


def test_presentation_independent_npc_start_precedes_later_sequential_contribution():
 s,b=scene(4);eid=s.story.active_event_id
 text='사진을 먼저 보여주면 좋겠어요. 제가 화면을 넘기면서 실제 안내판 사례를 설명할게요. 서윤 씨가 준비한 내용도 이어서 같이 발표해요.'
 reply='좋아, 사진과 안내판 사례부터 보여주자. 네 설명이 끝나면 내가 준비한 디자인 내용을 이어서 발표할게.'
 p=activity(s,'PARTICIPATE',text,reply)
 a,_,_=run(s,b,text,p)
 assert a.final_story.progression[eid].phase=='PERFORMING'
 assert eid not in a.story.event_results


@pytest.mark.parametrize('text,expected',[
 ('조사 자료를 설명하면서 함께 발표를 시작해요.',True),
 ('제가 화면을 넘겨주면서 같이 발표해요.',True),
 ('자료를 설명하면 함께 발표를 시작해요.',False),
 ('준비가 되면 같이 발표해요.',False),
])
def test_simultaneous_korean_connective_is_not_conditional(text,expected):
 from app.services.final_activity_evidence import joint_request
 assert joint_request(text)==expected


@pytest.mark.parametrize('text,quote,expected',[
 ('아, 저도 3조예요. 민재라고 해요. 반가워요! 같이 앉아도 되죠?','민재라고 해요. 반가워요!',True),
 ('저는 지우라고 합니다. 반갑습니다.','저는 지우라고 합니다. 반갑습니다.',True),
 ('반가워요라고 말하면 될까요?','반가워요',False),
 ('만약 처음 만난다면. 반가워요!','반가워요!',False),
 ('친구가 반가워요라고 말했어요.','반가워요',False),
 ('"반가워요!"라는 예문이에요.','반가워요!',False),
 ('반가워요라는 인사의 뜻을 알려 주세요.','반가워요',False),
])
def test_greeting_is_own_independent_clause_with_full_source_guards(text,quote,expected):
 from app.services.final_conversation import semantic_event
 from app.schemas.final_discussion import DiscussionProposal,EventMeaning
 from final_story_support import proposal
 s,b=scene(0);eid=s.story.active_event_id
 p=proposal('EVENT',eid,'good_impression',reply='반가워요.')
 p.discussion=DiscussionProposal(event_progress=EventMeaning(event_id=eid,outcome_id='good_impression',actor='player',evidence=quote))
 assert semantic_event(s,b,text,p)==expected


@pytest.mark.parametrize('text,actor,mode,expected',[
 ('서윤 씨는 발표하는 일 어떠세요?','character','PROPOSE',True),
 ('서윤 씨는 발표 담당 어떠신가요?','character','PROPOSE',True),
 ('발표하는 일은 누가 맡는지 알려 주세요.','character','PROPOSE',False),
 ('만약 서윤 씨는 발표하는 일 어떠세요?','character','PROPOSE',False),
 ('친구가 서윤 씨는 발표하는 일 어떠세요라고 했어요.','character','PROPOSE',False),
 ('서윤 씨는 발표를 맡지 말아요.','character','PROPOSE',False),
 ('서윤 씨는 발표하는 일 어떠세요?','player','PROPOSE',False),
 ('서윤 씨는 발표하는 일 어떠세요?','character','DECLARE',False),
])
def test_polite_role_proposal_not_question_lookup_or_confirmed_consent(text,actor,mode,expected):
 from app.schemas.final_discussion import RoleTerm
 from app.services.final_discussion import role_grounded
 assert role_grounded(text,RoleTerm(actor=actor,task='presentation',mode=mode,evidence=text))==expected


@pytest.mark.parametrize('text,expected',[
 ('같이 도서관으로 가요.','INVITE'),
 ('함께 도서관으로 가자.','INVITE'),
 ('지금 도서관으로 출발해요.',None),
 ('혼자 도서관으로 가요.',None),
 ('내일 같이 도서관으로 가요.',None),
 ('만약 같이 도서관으로 가요.',None),
 ('친구가 같이 도서관으로 가요라고 했어요.',None),
 ('같이 도서관으로 가지 말아요.',None),
])
def test_depart_label_without_pact_can_only_propose_source_bound_joint_invitation(text,expected):
 from app.services.final_discussion import semantic_movement
 from app.schemas.final_discussion import DiscussionProposal,MovementMeaning
 s,b=scene(2);s.pending_actions=[]
 meaning=DiscussionProposal(movement=MovementMeaning(intent='DEPART',location_id='loc_library',evidence=text))
 before=s.model_dump()
 result=semantic_movement(s,b,text,meaning,[])
 assert (result['type'] if result else None)==expected
 assert s.model_dump()==before


def test_depart_label_fresh_invitation_still_requires_director_consent_and_later_departure():
 from final_story_support import proposal
 from app.schemas.final_discussion import DiscussionProposal,MovementMeaning
 s,b=scene(2);s.pending_actions=[];s.scene.location_id='loc_classroom'
 text='같이 도서관으로 가요.'
 for reaction in ['ACCEPT','DECLINE','UNDECIDED']:
  p=proposal('NONE',reply='좋아요, 같이 가요.' if reaction=='ACCEPT' else '지금은 가지 않을래요.',reaction=reaction)
  p.discussion=DiscussionProposal(movement=MovementMeaning(intent='DEPART',location_id='loc_library',evidence=text))
  a,_,_=run(s,b,text,p)
  assert a.scene.location_id==s.scene.location_id
  if reaction=='ACCEPT':assert any(x.target_id=='loc_library' and x.status=='ACCEPTED' for x in a.pending_actions)
  else:assert not any(x.target_id=='loc_library' and x.status=='ACCEPTED' for x in a.pending_actions)


@pytest.mark.parametrize('text,expected',[
 ('같이 발표 화면을 다듬어요.',True),
 ('우리 설명을 사진 옆으로 옮겨요.',True),
 ('함께 사진과 설명의 간격을 맞춰요.',True),
 ('자료를 같이 좋아해요.',False),
 ('같이 본 자료가 예뻐요.',False),
 ('같이 발표 자료를 다듬고 싶어요.',False),
 ('내일 같이 발표 자료를 다듬어요.',False),
 ('만약 같이 발표 자료를 다듬어요.',False),
 ('서윤 씨 혼자 자료를 다듬어요.',False),
])
def test_polite_task_predicate_requires_collective_object_not_affect_or_plan(text,expected):
 from app.services.final_activity_evidence import joint_request
 assert joint_request(text)==expected


def test_real_broad_work_quote_with_polite_predicate_runs_only_current_joint_scene():
 s,b=scene(3);eid=s.story.active_event_id
 text='덕분에 좀 풀렸어요. 이제 사진은 제가 정리하고 글자 크기랑 간격은 서윤 씨가 봐주면서, 같이 발표 화면을 다듬어요. 읽는 순서대로 사진 옆에 설명을 맞춰 봐요.'
 reply='좋아요, 같이 다듬어요. 저는 글자 크기와 간격을 살펴보면서 사진 옆 설명이 읽는 순서에 맞는지 확인할게요.'
 p=activity(s,'WORK',text,reply)
 p.discussion.activity.evidence=text.split('. ',1)[1]
 a,_,_=run(s,b,text,p)
 assert a.final_story.progression[eid].phase=='WORKING'
 assert a.final_story.facts['project_solution']
 assert eid not in a.story.event_results and a.final_story.reward_ledger==s.final_story.reward_ledger


@pytest.mark.parametrize('text',[
 '같이 발표 자료를 다듬지 말아요.',
 '함께 자료를 고치지 마세요.',
 '우리 발표 화면을 바꾸지 말죠.',
 '지금 함께 사진을 옮기지 마요.',
])
def test_negative_imperative_overrides_current_work_label_without_state_effect(text):
 from app.services.final_activity_evidence import joint_request,source_span
 s,b=scene(3);eid=s.story.active_event_id;s.final_story.facts.pop('project_solution',None)
 assert not joint_request(text) and source_span(text,text) is None
 a,_,_=run(s,b,text,activity(s,'WORK',text,'좋아요, 함께 발표 자료를 다듬어요.'))
 assert not a.final_story.facts.get('project_solution')
 assert a.story.event_results==s.story.event_results
 assert a.final_story.reward_ledger==s.final_story.reward_ledger
 assert a.final_story.progression[eid].phase==s.final_story.progression[eid].phase


@pytest.mark.parametrize('text',[
 '같이 발표 자료를 바꾸면 좋겠어요.',
 '함께 사진을 옮겼으면 좋겠어요.',
 '우리 자료를 다듬고 싶어요.',
 '함께 자료를 고칠 계획이에요.',
])
def test_wish_or_conditional_cannot_use_general_polite_task_predicate(text):
 from app.services.final_activity_evidence import joint_request
 s,b=scene(3);s.final_story.facts.pop('project_solution',None)
 assert not joint_request(text)
 a,_,_=run(s,b,text,activity(s,'WORK',text,'좋아요, 함께 발표 자료를 다듬어요.'))
 assert not a.final_story.facts.get('project_solution')
 assert a.story.event_results==s.story.event_results and a.final_story.reward_ledger==s.final_story.reward_ledger
