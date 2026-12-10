"""Outcome acceptance policy, real-stance preservation and late-event authority."""
import pytest
from final_story_support import fixture_state,proposal,event_proposal
from test_final_engine_s1 import apply
from app.schemas.final_discussion import DiscussionProposal,EventMeaning


@pytest.mark.parametrize('index',[5,6,8,12,14,15])
@pytest.mark.parametrize('reaction',['ACCEPT','NONE','DECLINE','UNDECIDED'])
def test_common_events_follow_their_actual_outcome_reaction_policy(index,reaction):
 s,b=fixture_state(index);eid=s.story.active_event_id;text,p=event_proposal(b,eid)
 p.character_reaction=reaction;p.reply='고마워. 나도 함께 있으니 기뻐.'
 before=p.model_dump();a,_,d=apply(s,b,text,p)
 outcome=b.final_policy.events[eid].outcomes[b.final_policy.events[eid].positive]
 expected=reaction=='ACCEPT' or reaction=='NONE' and not outcome.reaction_accept
 assert d['approved']==expected and (a.story.event_status[eid]=='COMPLETED')==expected
 assert p.model_dump()==before  # NONE is never rewritten to acceptance.
 assert a.relationships['character_01'].status==s.relationships['character_01'].status
 if not expected:assert a.story==s.story and a.final_story.reward_ledger==s.final_story.reward_ledger


@pytest.mark.parametrize('annotated',[True,False])
@pytest.mark.parametrize('text',[
 '졸업 이후 회사 생활에 적응하는 네 모습이 참 대단해. 어렵더라도 네가 잘해내고 있다고 생각해.',
 '새로운 직장 생활에서 애쓰는 네가 자랑스러워. 힘든 일은 혼자 끙끙대지 말고 나한테 이야기해.',
 '서로 새로운 생활을 꾸려가는 게 뿌듯해. 네 새로운 시작을 진심으로 응원해.',
])
def test_current_career_support_does_not_require_duplicate_annotation_or_three_approval_verbs(text,annotated):
 s,b=fixture_state(14);eid=s.story.active_event_id
 p=proposal('EVENT',eid,'supportive',reaction='NONE',reply='고마워. 네 말에 힘이 나. 나도 함께 노력할게.')
 if annotated:p.discussion=DiscussionProposal(event_progress=EventMeaning(event_id=eid,outcome_id='supportive',actor='player',evidence=text.split('. ')[-1]))
 a,_,d=apply(s,b,text,p)
 assert d['approved'] and a.story.event_results[eid]=='supportive'
 assert a.story.active_event_id=='event_16_anniversary'
 assert a.scene.location_id==s.scene.location_id and a.pending_actions==s.pending_actions
 assert len(a.final_story.reward_ledger)==1 and p.character_reaction=='NONE'
 again,_,_=apply(a,b,text,p)
 assert again.final_story.reward_ledger==a.final_story.reward_ledger and again.relationships==a.relationships


@pytest.mark.parametrize('mutation',[
 'unrelated','future','hypothesis','quoted','third_party','negative','forged_source',
 'npc_refuses','npc_defers','wrong_location','remote','wrong_status','wrong_target',
])
def test_none_is_not_permission_to_bypass_source_scene_or_refusal(mutation):
 s,b=fixture_state(14);eid=s.story.active_event_id;text='네 새로운 직장 생활을 진심으로 응원해.'
 reply='고마워. 나도 네 새로운 생활을 응원해.'
 if mutation=='unrelated':text='오늘 점심 메뉴가 정말 맛있더라.'
 if mutation=='future':text='내일 네 새로운 직장 생활을 응원할 계획이야.'
 if mutation=='hypothesis':text='만약 네 새로운 직장 생활을 응원한다면?'
 if mutation=='quoted':text='"네 새로운 직장 생활을 진심으로 응원해"'
 if mutation=='third_party':text='친구가 네 새로운 직장 생활을 응원했다고 했어.'
 if mutation=='negative':text='네 새로운 직장 생활을 응원하지 않을래.'
 if mutation=='npc_refuses':reply='지금 그 이야기는 싫어. 그만해 줘.'
 if mutation=='npc_defers':reply='그 이야기는 보류하고 싶어.'
 if mutation=='wrong_location':s.scene.location_id='loc_classroom'
 if mutation=='remote':s.final_story.remote=True
 if mutation=='wrong_status':s.relationships['character_01'].status='FRIENDS'
 p=proposal('EVENT',eid,'supportive',reaction='NONE',reply=reply)
 p.discussion=DiscussionProposal(event_progress=EventMeaning(event_id=eid,outcome_id='supportive',actor='player',evidence='실제 발화에 없는 근거' if mutation=='forged_source' else text))
 if mutation=='wrong_target':p.action.target_id='event_16_anniversary';p.event_outcome='meaningful'
 a,_,d=apply(s,b,text,p)
 assert not d['approved'] and a.story==s.story and a.final_story.reward_ledger==s.final_story.reward_ledger


@pytest.mark.parametrize('index',[16,17])
@pytest.mark.parametrize('reaction',['NONE','DECLINE','UNDECIDED'])
def test_future_agreement_and_proposal_do_not_inherit_optional_reaction_policy(index,reaction):
 s,b=fixture_state(index);eid=s.story.active_event_id;text,p=event_proposal(b,eid)
 p.character_reaction=reaction
 a,_,d=apply(s,b,text,p)
 assert not d['approved'] and a.story==s.story and a.relationships==s.relationships


def test_optional_none_event_commit_replay_restart_and_narration(tmp_path):
 from app.database.store import GameStore,RequestConflict
 from app.services.final_narration import timeline
 from test_final_r5 import run,request
 s,b=fixture_state(14);eid=s.story.active_event_id
 store=GameStore(tmp_path/'only_test.sqlite3');s,token=store.create_session(s)
 text='네 새로운 직장 생활을 진심으로 응원해.'
 p=proposal('EVENT',eid,'supportive',reaction='NONE',reply='고마워. 네 말이 정말 든든해.')
 a,msg,mem=run(s,b,text,p);req=request(s,text)
 first=store.commit_turn(s.session_id,token,req,a,msg,mem)
 assert store.commit_turn(s.session_id,token,req,a,msg,mem)==first
 assert GameStore(store.path).get_state(s.session_id,token)==a
 assert len(store.list_messages(s.session_id,token))==2
 assert any(e.kind=='NARRATION' for e in timeline(store,s.session_id,token).entries)
 with pytest.raises(RequestConflict):store.commit_turn(s.session_id,token,req.model_copy(update={'message':'다른 입력'}),a,msg,mem)
 assert p.character_reaction=='NONE'
