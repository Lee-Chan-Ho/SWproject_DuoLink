"""Movement consent/phase regressions, synthetic states and offline proposals only."""
import pytest
from app.schemas.game import PendingAction,StoredMessage
from app.schemas.final_state import SharedPromise
from app.schemas.final_discussion import DiscussionProposal,MovementMeaning,SavedOffer
from app.schemas.common import TurnRequest
from app.services.final_director import FinalDirector
from app.services.final_resolver import resolve_final
from app.services.final_narration import transition_cues,timeline
from app.database.store import GameStore
from final_story_support import proposal
from test_final_r5 import scene,run


def state_at(location='loc_classroom'):
 s,b=scene(5);s.scene.location_id=location;s.pending_actions=[];s.final_story.promises={}
 return s,b


def saved_offer(s,target,status='PROPOSED'):
 s.pending_actions=[PendingAction(action_id='npc_offer',action_type='MOVE',target_id=target,status=status)]
 s.final_story.promises['npc_offer']=SharedPromise(target_id=target,status=status,accepted=status=='ACCEPTED',created_day=s.final_story.day,deadline=s.final_story.day+1)
 s.final_story.discussion.offers=[SavedOffer(offer_id='delivered',kind='movement',source_request_id='npc_offer',location_id=target)]


def movement(text,target='loc_library',intent='DEPART',reaction='ACCEPT',raw='ACCEPT',quote=None):
 p=proposal(raw,target if raw!='NONE' else None,reply='좋아요. 같이 가요.',reaction=reaction)
 p.discussion=DiscussionProposal(movement=MovementMeaning(intent=intent,location_id=target,evidence=quote or text)) if len(quote or text)>=2 else None
 return p


@pytest.mark.parametrize('text',[
 '같이 도서관으로 이동하자.', '도서관으로 가자', '그럼 도서관 먼저 이동하자',
 '이동하자', '지금 강의실에서 나와 도서관으로 출발하자.', '출발!', '도서관 이동!',
])
def test_saved_npc_offer_and_current_departure_can_accept_and_move_atomically(text):
 s,b=state_at();saved_offer(s,'loc_library')
 a,_,_=run(s,b,text,movement(text))
 assert a.scene.location_id=='loc_library' and not a.pending_actions
 assert a.final_story.promises['npc_offer'].status=='FULFILLED'
 assert a.final_story.promises['npc_offer'].accepted
 assert a.state_version==s.state_version+1
 assert a.relationships==s.relationships and a.story==s.story
 assert a.final_story.reward_ledger==s.final_story.reward_ledger
 assert any('도서관' in x for x in transition_cues(s,a,b))


@pytest.mark.parametrize('text',['그래!','네, 좋아요.','응','그렇게 해요'])
def test_assent_to_saved_offer_survives_intervening_conversation_but_does_not_move(text):
 s,b=state_at();saved_offer(s,'loc_library')
 history=[StoredMessage(message_id=99,turn_id='later_reminder',speaker='CHARACTER',character_id='character_01',content='도서관부터 같이 가요.',created_at='2026-01-01')]
 a,_,_=run(s,b,text,movement(text,intent='ACCEPT'),history)
 assert a.scene.location_id==s.scene.location_id
 assert a.pending_actions[0].status=='ACCEPTED' and a.pending_actions[0].action_id=='npc_offer'
 assert set(a.final_story.promises)=={'npc_offer'}


@pytest.mark.parametrize('origin,target',[
 ('loc_library','loc_classroom'),('loc_classroom','loc_library'),('loc_library','loc_cafe'),
])
def test_legal_route_legs_keep_consent_departure_narration_and_rewards(origin,target):
 s,b=state_at(origin);place=next(x.name for x in b.locations if x.location_id==target)
 text=f'오늘 같이 {place}로 가서 이야기해요.'
 p=movement(text,target,'INVITE',raw='INVITE')
 a,_,_=run(s,b,text,p)
 assert a.scene.location_id==origin and a.pending_actions[0].status=='ACCEPTED'
 text=f'이제 같이 {place}로 출발해요. 가면서 음악 이야기도 나눠요.'
 p=movement(text,target,quote=text.split('. ')[0]+'.')
 z,_,_=run(a,b,text,p)
 assert z.scene.location_id==target and not z.pending_actions
 assert z.relationships==s.relationships and z.final_story.reward_ledger==s.final_story.reward_ledger


def test_today_and_unrelated_reassurance_do_not_invalidate_current_invitation():
 s,b=state_at('loc_library')
 text='오늘이 발표 날이네요. 같이 강의실로 가서 준비한 자료로 발표해요.'
 a,_,_=run(s,b,text,movement(text,'loc_classroom','INVITE',raw='INVITE',quote=text.split('. ')[1]))
 assert a.pending_actions[0].status=='ACCEPTED' and a.scene.location_id=='loc_library'
 text='긴장하지 마요. 제가 옆에서 도울게요. 이제 같이 강의실로 출발해요!'
 z,_,_=run(a,b,text,movement(text,'loc_classroom',raw='NONE',quote='이제 같이 강의실로 출발해요!'))
 assert z.scene.location_id=='loc_classroom'


def test_fresh_invitation_has_no_same_turn_movement_without_prior_offer():
 s,b=state_at()
 text='같이 도서관으로 출발해요.'
 a,_,_=run(s,b,text,movement(text,raw='NONE'))
 assert a.scene.location_id==s.scene.location_id and a.pending_actions[0].status=='ACCEPTED'


def test_repeated_destination_uses_same_pending_and_does_not_duplicate_agreement():
 s,b=state_at();saved_offer(s,'loc_library')
 text='그럼 도서관 먼저 갈까?'
 a,_,_=run(s,b,text,movement(text,intent='INVITE'))
 assert len(a.pending_actions)==1 and a.pending_actions[0].status=='ACCEPTED'
 z,_,_=run(a,b,text,movement(text,intent='INVITE'))
 assert len(z.pending_actions)==1 and set(z.final_story.promises)=={'npc_offer'}
 assert z.scene.location_id==s.scene.location_id


@pytest.mark.parametrize('text',[
 '만약 도서관으로 출발하자.', '친구가 도서관으로 출발하자고 했어요.',
 '"도서관으로 출발하자"라는 문장 예시야.', '도서관으로 가지 말아요.',
 '도서관으로 이동하지 마세요.', '도서관으로 출발하지 않을래.',
 '내일 도서관으로 출발하자.', '나중에 도서관으로 가자.',
 '도서관으로 이동했어요.', '아까 도서관에 갔어요.',
 '도서관으로 이동하면 좋겠어요.', '왜 도서관으로 이동이 반영되지 않지?',
 '도서관으로 출발하자. 아니, 지금은 가지 않을래.',
])
def test_false_departure_cannot_override_saved_proposal(text):
 s,b=state_at();saved_offer(s,'loc_library')
 a,_,_=run(s,b,text,movement(text))
 assert a.scene.location_id==s.scene.location_id
 assert a.final_story.promises['npc_offer'].status!='FULFILLED'
 assert a.final_story.reward_ledger==s.final_story.reward_ledger


@pytest.mark.parametrize('reaction',['DECLINE','UNDECIDED'])
def test_current_character_refusal_overrides_prior_offer(reaction):
 s,b=state_at();saved_offer(s,'loc_library')
 text='도서관으로 출발하자.'
 a,_,_=run(s,b,text,movement(text,reaction=reaction))
 assert a.scene.location_id==s.scene.location_id
 assert a.final_story.promises['npc_offer'].status=='PROPOSED'


@pytest.mark.parametrize('fault',['expired','missing','wrong_target','cancelled'])
def test_pending_is_not_sufficient_without_matching_live_promise(fault):
 s,b=state_at();saved_offer(s,'loc_library');record=s.final_story.promises['npc_offer']
 if fault=='expired':record.deadline=s.final_story.day-1
 elif fault=='missing':s.final_story.promises.clear()
 elif fault=='wrong_target':record.target_id='loc_cafe'
 else:record.status='CANCELLED'
 text='도서관으로 출발하자.'
 a,_,_=run(s,b,text,movement(text))
 assert a.scene.location_id==s.scene.location_id


def test_unreachable_final_destination_cannot_use_the_waypoint_agreement():
 s,b=state_at();saved_offer(s,'loc_library')
 text='지금 카페로 출발해요.'
 a,_,_=run(s,b,text,movement(text,'loc_cafe'))
 assert a.scene.location_id=='loc_classroom' and a.pending_actions[0].target_id=='loc_library'


def test_explicit_replacement_requires_new_valid_route_and_character_consent():
 s,b=state_at('loc_library');saved_offer(s,'loc_classroom')
 text='강의실 말고 카페로 같이 갈까요?'
 p=movement(text,'loc_cafe','INVITE',raw='INVITE')
 a,_,_=run(s,b,text,p)
 assert a.scene.location_id=='loc_library'
 assert a.final_story.promises['npc_offer'].status=='CANCELLED'
 assert a.pending_actions[0].target_id=='loc_cafe' and a.pending_actions[0].status=='ACCEPTED'
 z,_,_=run(s,b,text,p.model_copy(update={'character_reaction':'DECLINE'}))
 assert z.pending_actions==s.pending_actions and z.final_story.promises==s.final_story.promises


def test_turn_and_narration_commit_replay_without_duplicate_messages_or_rewards(tmp_path):
 s,b=state_at();saved_offer(s,'loc_library')
 store=GameStore(tmp_path/'new.sqlite3');s,token=store.create_session(s)
 text='도서관으로 출발해요.';request=TurnRequest(request_id='one_departure',expected_state_version=s.state_version,message=text)
 from app.services.final_turn import FinalTurnProcessor
 from test_final_r5 import OfflineProvider
 a,msg,mem=FinalTurnProcessor(OfflineProvider(movement(text))).process(s,request,b,[],[])
 first=store.commit_turn(s.session_id,token,request,a,msg,mem,narration_bundle=b);page=timeline(store,s.session_id,token)
 assert any(x.kind=='NARRATION' and '도서관' in x.content for x in page.entries)
 assert store.commit_turn(s.session_id,token,request,a,msg,mem,narration_bundle=b)==first
 assert timeline(store,s.session_id,token)==page and len(store.list_messages(s.session_id,token))==2
 assert store.get_state(s.session_id,token).scene.location_id=='loc_library'
 assert store.get_state(s.session_id,token).final_story.reward_ledger==s.final_story.reward_ledger


def test_depart_after_assent_can_omit_destination_but_not_invent_one():
 s,b=state_at();saved_offer(s,'loc_library','ACCEPTED')
 p=proposal('NONE',reply='좋아요, 가요.')
 a,_,_=run(s,b,'같이 가자',p)
 assert a.scene.location_id=='loc_library'
 s.pending_actions=[];s.final_story.promises={}
 z,_,_=run(s,b,'같이 가자',p)
 assert z.scene.location_id==s.scene.location_id


@pytest.mark.parametrize('text',['아니요','싫어요','다음에요'])
def test_short_refusal_cancels_the_current_offer_instead_of_moving(text):
 s,b=state_at();saved_offer(s,'loc_library')
 p=movement(text,intent='DECLINE',raw='DECLINE')
 history=[StoredMessage(message_id=1,turn_id='npc_offer',speaker='CHARACTER',character_id='character_01',content='도서관에 같이 갈까요?',created_at='2026-01-01')]
 a,_,_=run(s,b,text,p,history)
 assert a.scene.location_id==s.scene.location_id and not a.pending_actions
 assert a.final_story.promises['npc_offer'].status=='CANCELLED'


def test_expired_offer_needs_new_invitation_and_cannot_be_used_for_departure():
 s,b=state_at();saved_offer(s,'loc_library');s.final_story.promises['npc_offer'].deadline=s.final_story.day-1
 text='도서관으로 출발해요.'
 a,_,_=run(s,b,text,movement(text))
 assert a.scene.location_id==s.scene.location_id
 text='오늘 도서관으로 같이 갈까요?'
 z,_,_=run(s,b,text,movement(text,intent='INVITE',raw='INVITE'))
 assert z.scene.location_id==s.scene.location_id and z.pending_actions[0].status=='ACCEPTED'
 assert z.pending_actions[0].action_id!='npc_offer' and z.final_story.promises['npc_offer'].status=='EXPIRED'


def test_proposed_pending_without_delivered_npc_offer_cannot_accept_and_depart_together():
 s,b=state_at();saved_offer(s,'loc_library');s.final_story.discussion.offers=[]
 text='지금 도서관으로 출발해요.'
 a,_,_=run(s,b,text,movement(text))
 assert a.scene.location_id==s.scene.location_id and a.pending_actions[0].status=='PROPOSED'


def test_bare_reply_after_unrelated_dialogue_does_not_target_old_pending():
 s,b=state_at();saved_offer(s,'loc_library')
 history=[StoredMessage(message_id=99,turn_id='unrelated',speaker='CHARACTER',character_id='character_01',content='그 영화는 재미있었어요?',created_at='2026-01-01')]
 for text,intent in [('그래!','ACCEPT'),('싫어요','DECLINE')]:
  a,_,_=run(s,b,text,movement(text,intent=intent),history)
  assert a.pending_actions==s.pending_actions and a.scene==s.scene


def test_unapproved_movement_feedback_does_not_invent_internal_system_explanation():
 s,b=state_at();saved_offer(s,'loc_library')
 p=proposal('NONE',reply='나도 왜 이동이 반영되지 않았는지는 모르겠어요. 아직 강의실이에요.')
 a,reply,_=run(s,b,'왜 장소가 도서관이 아니지?',p)
 assert a.scene.location_id==s.scene.location_id and a.pending_actions==s.pending_actions
 assert '반영' not in reply.content and '강의실' in reply.content and '도서관' in reply.content
