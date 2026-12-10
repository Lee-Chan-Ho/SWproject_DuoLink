"""Late-scene evidence and authority guards; no external model or user DB."""
import pytest
from final_story_support import fixture_state,proposal,event_proposal
from test_final_engine_s1 import apply
from app.services.final_director import main_ids
from app.services.final_conversation import semantic_event
from app.services.final_guidance import event_situation
from app.schemas.final_discussion import DiscussionProposal,EventMeaning


MEETING=[
 ('이렇게 과제 걱정 없이 둘이 만나니까 좋네. 쉬는 날엔 뭘 해?', '나도 과제 말고 편하게 만나니까 좋아. 음악을 들어.'),
 ('오늘 너랑 커피도 마시고 이런저런 이야기도 나눠서 정말 즐거웠어. 앞으로도 둘만의 시간을 보내고 싶어. 너는 어땠어?', '나도 오늘 같이 커피 마시면서 이야기해서 즐거웠어.'),
 ('서윤아, 우리 이렇게 만나서 편하네. 나중에 노래도 추천해 줘.', '나도 함께 만나니 좋아.'),
]

@pytest.mark.parametrize('text,reply',MEETING)
@pytest.mark.parametrize('annotation',[False,True])
def test_current_meeting_experience_survives_followup_wish_question_and_optional_quote(text,reply,annotation):
 s,b=fixture_state(5);eid=s.story.active_event_id
 p=proposal('EVENT',eid,'met',reply=reply)
 if annotation:p.discussion=DiscussionProposal(event_progress=EventMeaning(event_id=eid,outcome_id='met',actor='shared',evidence=text.split('. ')[0]+'.'))
 a,_,d=apply(s,b,text,p)
 assert d['approved'] and a.story.event_results[eid]=='met'
 assert a.story.active_event_id==main_ids(b)[6] and a.relationships['character_01'].status==s.relationships['character_01'].status
 assert len(a.final_story.reward_ledger)==1 and a.pending_actions==s.pending_actions
 again,_,_=apply(a,b,text,p)
 assert again.final_story.reward_ledger==a.final_story.reward_ledger and again.relationships==a.relationships

@pytest.mark.parametrize('text',[
 '내일 둘이 만나서 즐거운 시간을 보냈으면 좋겠어.',
 '만약 오늘 둘이 만나서 즐거웠다면?',
 '친구가 오늘 둘이 만나서 즐거웠다고 말했어.',
 '오늘 둘이 만나서 즐거웠다는 예문을 설명해 줘.',
 '"오늘 둘이 만나서 즐거웠어"',
 '오늘 너랑 커피도 마시고 이야기도 나눠서 즐겁지는 않았어.',
 '오늘 둘이 만나니까 좋네. 아니 만남을 취소할게.',
 '오늘 정말 즐거웠어.',
 '오늘 둘이 만나고 싶어.',
 '오늘은 둘이 커피를 마시자.',
])
def test_no_meeting_completion_from_plan_third_party_quotation_refusal_or_unspecified_chat(text):
 s,b=fixture_state(5);p=proposal('EVENT',s.story.active_event_id,'met',reply='나도 오늘 함께 만나니까 좋아.')
 assert not semantic_event(s,b,text,p)
 # The complete resolver must not recover these sources through another gate.
 a,_,d=apply(s,b,text,p)
 assert not d['approved'] and a.story==s.story and a.final_story.reward_ledger==s.final_story.reward_ledger

@pytest.mark.parametrize('change',['missing_fact','wrong_place','remote','decline','undecided','forged_quote'])
def test_current_meeting_never_bypasses_director_or_evidence(change):
 s,b=fixture_state(5);text,reply=MEETING[0];eid=s.story.active_event_id;p=proposal('EVENT',eid,'met',reply=reply)
 if change=='missing_fact':s.final_story.facts['personal_meeting']=False
 if change=='wrong_place':s.scene.location_id='loc_classroom'
 if change=='remote':s.final_story.remote=True
 if change in {'decline','undecided'}:p.character_reaction=change.upper()
 if change in {'forged_quote'}:p.discussion=DiscussionProposal(event_progress=EventMeaning(event_id=eid,outcome_id='met',actor='third_party' if change=='wrong_actor' else 'shared',evidence='만들어 낸 근거' if change=='forged_quote' else text))
 a,_,d=apply(s,b,text,p)
 assert not d['approved'] and a.story==s.story and a.final_story.reward_ledger==s.final_story.reward_ledger

@pytest.mark.parametrize('index,text',[
 (11,'서윤아, 함께 졸업식에 참석했어. 앞으로는 어떤 하루를 보내고 싶어?'),
 (12,'서윤아, 처음 함께한 프로젝트를 떠올리니 기억나. 내일은 뭘 할까?'),
 (14,'서윤아, 네 새로운 직장 생활을 응원할게. 다음 주에도 편하게 이야기하자.'),
])
def test_low_risk_later_scene_accepts_current_statement_before_followup(index,text):
 s,b=fixture_state(index);eid=s.story.active_event_id
 p=proposal('EVENT',eid,b.final_policy.events[eid].positive,reply='함께 이야기하니 좋아.')
 a,_,d=apply(s,b,text,p)
 assert d['approved'] and a.story.event_status[eid]=='COMPLETED'
 assert a.scene.location_id==s.scene.location_id and a.scene.revision==s.scene.revision+1 and a.pending_actions==s.pending_actions

@pytest.mark.parametrize('index',range(5,18))
def test_all_thirteen_later_event_positive_paths_and_one_shot_rewards(index):
 s,b=fixture_state(index);eid=s.story.active_event_id;text,p=event_proposal(b,eid)
 a,_,d=apply(s,b,text,p)
 assert d['approved'] and a.story.event_status[eid]=='COMPLETED'
 assert len(a.final_story.reward_ledger)==1
 if index not in {7,17}:
  again,_,_=apply(a,b,text,p)
  assert again.final_story.reward_ledger==a.final_story.reward_ledger

@pytest.mark.parametrize('index',range(5,18))
def test_all_thirteen_later_events_block_wrong_location(index):
 s,b=fixture_state(index);eid=s.story.active_event_id;s.scene.location_id='loc_home';text,p=event_proposal(b,eid)
 a,_,d=apply(s,b,text,p)
 assert not d['approved'] and a.story==s.story and a.relationships==s.relationships

@pytest.mark.parametrize('index',[5,6,8,9,10,11,12,13,14,15,16,17])
def test_remote_contact_cannot_imitate_a_colocated_later_event(index):
 s,b=fixture_state(index);eid=s.story.active_event_id;s.final_story.remote=True;text,p=event_proposal(b,eid)
 a,_,d=apply(s,b,text,p)
 assert not d['approved'] and a.story==s.story and a.final_story.reward_ledger==s.final_story.reward_ledger


def test_meeting_context_describes_current_experience_not_repeated_invitation():
 s,b=fixture_state(5);e=next(e for e in b.events if e.event_id==s.story.active_event_id)
 assert '현재 장면' in event_situation(s,e,b)
 assert '처음 초대하는 상황으로 되돌리지 않는다' in event_situation(s,e,b)
 s.scene.location_id='loc_classroom';assert '이동은 따로 합의하고 출발한다' in event_situation(s,e,b)


def test_event_meaning_rejects_third_party_actor_at_schema_boundary():
 from pydantic import ValidationError
 with pytest.raises(ValidationError):EventMeaning(event_id='event_06_personal_meeting',outcome_id='met',actor='third_party',evidence='친구가 만났대요.')


@pytest.mark.parametrize('index',range(5,18))
def test_event_candidates_and_director_agree_on_colocation(index):
 from app.services.final_context import action_options
 s,b=fixture_state(index);eid=s.story.active_event_id
 if index not in {7,16,17}:assert any(x['type']=='EVENT' and x['target_id']==eid for x in action_options(s,b))
 s.final_story.remote=True
 assert not any(x['type']=='EVENT' and x['target_id']==eid for x in action_options(s,b))
 # The independent breakup path is allowed remotely; no invented location restriction.
 if s.relationships['character_01'].status=='DATING':assert any(x['type']=='BREAKUP' for x in action_options(s,b))



def test_current_meeting_commit_restart_replay_and_narration_are_one_transaction(tmp_path):
 from app.database.store import GameStore,RequestConflict
 from app.services.final_narration import timeline
 from test_final_r5 import run,request
 s,b=fixture_state(5);store=GameStore(tmp_path/'only_test.sqlite3');s,token=store.create_session(s)
 text,reply=MEETING[0];p=proposal('EVENT',s.story.active_event_id,'met',reply=reply)
 a,message,memories=run(s,b,text,p);req=request(s,text)
 result=store.commit_turn(s.session_id,token,req,a,message,memories)
 assert store.commit_turn(s.session_id,token,req,a,message,memories)==result
 restarted=GameStore(store.path)
 restored=restarted.get_state(s.session_id,token)
 assert restored.story.event_results['event_06_personal_meeting']=='met'
 assert restored.final_story.reward_ledger==a.final_story.reward_ledger
 assert len(store.list_messages(s.session_id,token))==2
 entries=timeline(restarted,s.session_id,token).entries
 assert [e.kind for e in entries][:2]==['PLAYER','CHARACTER'] and any(e.kind=='NARRATION' for e in entries)
 with pytest.raises(RequestConflict):store.commit_turn(s.session_id,token,req.model_copy(update={'message':'다른 내용'}),a,message,memories)
 assert restarted.get_state(s.session_id,token)==restored


@pytest.mark.parametrize('index,kind,text',[
 (6,'SHARE_FEELINGS','우리 감정을 솔직하게 나눠 보자.'),
 (10,'RESOLVE_CONFLICT','사과와 행동 개선을 바탕으로 다시 합의하자.'),
])
def test_dedicated_capability_completes_only_its_current_eligible_event(index,kind,text):
 s,b=fixture_state(index);eid=s.story.active_event_id
 if index==10:s.final_story.facts.update(conflict=True,improved=True)
 a,_,d=apply(s,b,text,proposal(kind,'character_01'))
 assert d['approved'] and a.story.event_status[eid]=='COMPLETED'
 assert a.relationships['character_01'].status==s.relationships['character_01'].status
 assert len(a.final_story.reward_ledger)==1

@pytest.mark.parametrize('repaired,improved',[(False,False),(True,False),(False,True)])
def test_raw_current_crisis_event_cannot_bypass_actual_fault_repair(repaired,improved):
 s,b=fixture_state(10);s.final_story.faults={'actual_fault':'break_promise'}
 s.final_story.apologized=['actual_fault'] if repaired else []
 s.final_story.facts.update(conflict=True,improved=improved)
 text,p=event_proposal(b,s.story.active_event_id)
 a,_,d=apply(s,b,text,p)
 assert not d['approved'] and a.story==s.story and a.final_story.facts['conflict']


def test_sharing_before_current_feelings_event_does_not_skip_personal_meeting():
 s,b=fixture_state(5);eid=s.story.active_event_id;s.scene.location_id='loc_park'
 a,_,d=apply(s,b,'우리 감정을 솔직하게 나눠 보자.',proposal('SHARE_FEELINGS','character_01'))
 assert d['approved'] and a.story.active_event_id==eid and a.final_story.reward_ledger==s.final_story.reward_ledger
