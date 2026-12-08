"""Contextual evidence regressions, synthetic CPU only; original tests unchanged."""
import pytest
from final_story_support import fixture_state,proposal,event_proposal
from test_final_engine_s1 import apply,history
from app.schemas.final_discussion import DiscussionProposal,EventMeaning
from app.services.final_conversation import semantic_event


def candidate(s,text,reply,annotated=True):
 eid=s.story.active_event_id
 p=proposal('EVENT',eid,outcome='met' if eid=='event_06_personal_meeting' else None,reply=reply)
 if annotated:p.discussion=DiscussionProposal(event_progress=EventMeaning(event_id=eid,outcome_id=p.event_outcome or 'shared',actor='shared',evidence=text))
 return p

@pytest.mark.parametrize('text,reply',[
 ('오늘 너랑 카페에서 이야기하고 공원에도 같이 와서 정말 즐거웠어. 과제와 상관없이 이렇게 만나니까 더 좋네.','나도 편하게 시간 보내니까 좋았어. 오늘 같이 만나서 즐거웠어.'),
 ('나도 오늘 정말 즐거웠어. 너랑 둘이 만나서 이야기하니까 서로를 더 잘 알게 된 것 같아.','나도 그래. 다른 모습을 볼 수 있어서 좋았어.'),
 ('오늘 너와 둘이 만나서 정말 즐거웠어. 너랑 함께 있으면 마음이 편하고, 점점 특별하게 느껴져.','나도 함께 있으면 편하고 좋아. 그 말이 기뻐.'),
 ('우리 오늘 이렇게 얼굴 보고 얘기하니 안심되네. 하고 싶은 말을 편히 할 수 있었어.','응, 나도 그래.'),
 ('둘이 있는 지금이 꽤 소중하네. 어제와는 또 다르게 느껴져.','나도 이런 느낌이 들어.'),
 ('나 오늘 좀 긴장했었거든. 너랑 여기 앉아 있으니 어느새 웃게 되네.','응, 나도 그래. 덕분에 기분 좋아.'),
])
@pytest.mark.parametrize('annotated',[True,False])
def test_connected_current_evidence_does_not_require_identical_activity_words(text,reply,annotated):
 s,b=fixture_state(5);s.scene.location_id='loc_park';p=candidate(s,text,reply,annotated)
 a,_,d=apply(s,b,text,p)
 assert d['approved'] and a.story.event_results[s.story.active_event_id]=='met'
 assert a.relationships['character_01'].status=='FRIENDS' and not a.story.ending_id
 assert a.scene.location_id==s.scene.location_id and not a.pending_actions
 assert len(a.final_story.reward_ledger)==1

@pytest.mark.parametrize('text',[
 '오늘 날씨가 좋아.', '서윤아, 오늘 시험 점수가 좋아서 기뻐.', '오늘 우리나라 경제가 좋아서 기뻐.',
 '우리 음악 취향이 비슷하네.', '오늘. 우리.',
 '내일 너랑 여기 앉아 있고 싶어.', '오늘 둘이 커피를 마시자.',
 '만약 오늘 둘이 시간 보내서 좋았다면?',
 '친구가 오늘 둘이 만나서 정말 좋았다고 했어.',
 '"오늘 너랑 함께 해서 정말 좋았어"',
 '오늘 너와 둘이 있어서 좋았다는 예문을 설명해 줘.',
 '오늘 너랑 여기서 같이 시간 보냈어. 하지만 즐겁지는 않았어.',
 '오늘 너랑 이렇게 있으니 좋아. 아니, 방금 말은 취소할게.',
 '오늘 우리 이렇게 만났다고 가정하고 설명해 줘.',
 '다음 주에 같이 가면 즐거울 것 같아.', '동생이 오늘 너랑 여기서 지내니 즐거웠대.', '민수가 오늘 너랑 둘이 만나니까 좋았대.', '오늘 너랑 이렇게 함께 있으니 좋아. 아니 그런 일은 없어.',
])
def test_event_accept_labels_cannot_establish_an_unrelated_or_unreal_scene(text):
 s,b=fixture_state(5);s.scene.location_id='loc_park';p=candidate(s,text,'나도 그래. 정말 좋아.')
 a,_,d=apply(s,b,text,p)
 assert not d['approved'] and a.story==s.story and a.relationships==s.relationships
 assert a.final_story.reward_ledger==s.final_story.reward_ledger

@pytest.mark.parametrize('reply',[
 '지금 그 말에는 동의할 수 없어.', '나도 그렇지만 오늘 만남은 싫었어.',
 '오늘은 그런 이야기를 하고 싶지 않아.', '오늘 점심 메뉴가 맛있었어.', '나도 오늘 시험 점수가 좋아서 기뻐.',
])
def test_actual_npc_response_must_refer_or_assent_not_merely_have_accept_label(reply):
 s,b=fixture_state(5);text='오늘 너와 이렇게 있으니 한결 편하고 기뻐.'
 a,_,d=apply(s,b,text,candidate(s,text,reply))
 assert not d['approved'] and a.story==s.story

@pytest.mark.parametrize('text',['나도 그래. 정말 좋았어.','응, 오늘 정말 기분이 좋아.'])
def test_short_reply_needs_recent_delivered_current_scene_source(text):
 s,b=fixture_state(5);s.scene.location_id='loc_park';p=candidate(s,text,'나도 그래. 함께 있으니 좋아.')
 recent=history('오늘 너랑 여기 이렇게 있으니 기분이 좋네.')
 a,_,d=apply(s,b,text,p,recent);assert d['approved'] and a.story.event_results[s.story.active_event_id]=='met'
 for unrelated in [(),history('발표는 내가 맡을게.'),history('다음 주에 같이 만나자.'),history('오늘 날씨가 좋네.')]:
  failed,_,d=apply(s,b,text,p,unrelated);assert not d['approved'] and failed.story==s.story

@pytest.mark.parametrize('change',['no_meeting','wrong_location','remote','wrong_chapter','wrong_event','wrong_result','forged_source','proposal_decline','proposal_undecided'])
def test_contextual_source_never_overrides_state_or_source_authority(change):
 s,b=fixture_state(5);s.scene.location_id='loc_park';text='오늘 너랑 이렇게 함께 있으니 한결 편해.';p=candidate(s,text,'응, 나도 그래.')
 if change=='no_meeting':s.final_story.facts['personal_meeting']=False
 if change=='wrong_location':s.scene.location_id='loc_classroom'
 if change=='remote':s.final_story.remote=True
 if change=='wrong_chapter':s.final_story.chapter=2
 if change=='wrong_event':p.action.target_id='event_07_feelings'
 if change=='wrong_result':p.event_outcome='shared'
 if change=='forged_source':p.discussion.event_progress.evidence='원문에 존재하지 않는 말'
 if change.startswith('proposal_'):p.character_reaction=change.split('_')[1].upper()
 a,_,d=apply(s,b,text,p);assert not d['approved'] and a.story==s.story and a.relationships==s.relationships

@pytest.mark.parametrize('index,text',[
 (6,'너와 이렇게 있으니 긴장이 풀려. 서로를 더 잘 알게 된 기분이야.'),
 (12,'우리 학교를 둘러보니 그때가 떠오르네. 처음 강의실에서 함께했던 순간이 생각나.'),
 (14,'우리 새 직장 생활도 잘 견뎌보자. 네 노력을 진심으로 응원해.'),
 (15,'우리 함께한 시간이 참 소중하네. 처음 만난 날을 이렇게 기념하니 묘하다.'),
])
def test_shared_source_frames_support_other_low_risk_events_without_new_relationship_authority(index,text):
 s,b=fixture_state(index);eid=s.story.active_event_id;outcome=b.final_policy.events[eid].positive
 p=proposal('EVENT',eid,outcome=outcome,reply='응, 나도 그래. 그 말이 기뻐.')
 p.discussion=DiscussionProposal(event_progress=EventMeaning(event_id=eid,outcome_id=outcome,actor='shared',evidence=text))
 a,_,d=apply(s,b,text,p);assert d['approved'] and a.story.event_status[eid]=='COMPLETED'
 assert a.relationships['character_01'].status==s.relationships['character_01'].status

@pytest.mark.parametrize('index',[7,10,13,16,17])
def test_critical_raw_event_cannot_use_shared_context_to_bypass_its_own_rules(index):
 s,b=fixture_state(index);eid=s.story.active_event_id;outcome=b.final_policy.events[eid].positive
 if index==13:s.final_story.facts['graduated']=False
 if index==10:s.final_story.faults={'fault':'break_promise'};s.final_story.facts.update(improved=False,conflict=True)
 text='오늘 우리 함께 이렇게 있으니 정말 기뻐. 앞으로 잘 지내자.'
 p=proposal('EVENT',eid,outcome=outcome,reply='응, 나도 그래.')
 p.discussion=DiscussionProposal(event_progress=EventMeaning(event_id=eid,outcome_id=outcome,actor='shared',evidence=text))
 a,_,d=apply(s,b,text,p);assert not d['approved'] and a.story==s.story


def test_one_shot_reward_and_request_replay_remain_atomic(tmp_path):
 from app.database.store import GameStore,RequestConflict
 from app.services.final_narration import timeline
 from test_final_r5 import run,request
 s,b=fixture_state(5);s.scene.location_id='loc_park';store=GameStore(tmp_path/'test_only.sqlite3');s,token=store.create_session(s)
 text='오늘 너랑 이렇게 있으니 참 편하고 기쁘네.';p=candidate(s,text,'응, 나도 그래.')
 a,msg,mem=run(s,b,text,p);req=request(s,text)
 first=store.commit_turn(s.session_id,token,req,a,msg,mem)
 assert store.commit_turn(s.session_id,token,req,a,msg,mem)==first
 saved=GameStore(store.path).get_state(s.session_id,token);assert saved==a
 assert len(store.list_messages(s.session_id,token))==2
 assert any(e.kind=='NARRATION' for e in timeline(store,s.session_id,token).entries)
 with pytest.raises(RequestConflict):store.commit_turn(s.session_id,token,req.model_copy(update={'message':'다른 요청'}),a,msg,mem)
 assert store.get_state(s.session_id,token)==a


@pytest.mark.parametrize('index,topic,text',[
 (6,'오늘 서로의 마음에 관해 듣고 싶어. 어떤 관계가 편해?', '나도 그래. 네 곁에서 긴장이 풀려.'),
 (8,'지원했던 회사에 합격했어. 네게 이 소식을 먼저 알려주고 싶었어.', '와, 정말 대단하다. 나까지 뿌듯해.'),
 (12,'처음 함께한 학교의 추억을 돌아보니 묘하네.', '그때 참 따뜻했지. 나도 그래.'),
 (15,'오늘 우리 기념일이야. 함께한 시간이 소중하네.', '그 시간이 참 소중해. 나도 같은 느낌이야.'),
])
def test_recent_delivered_event_topic_can_ground_anaphoric_reply(index,topic,text):
 s,b=fixture_state(index);eid=s.story.active_event_id;s.final_story.discussion.scene_event_id=eid
 p=proposal('EVENT',eid,b.final_policy.events[eid].positive,reply='응, 나도 그래. 고마워.')
 p.discussion=DiscussionProposal(event_progress=EventMeaning(event_id=eid,outcome_id=p.event_outcome,actor='shared',evidence=text))
 a,_,d=apply(s,b,text,p,history(topic));assert d['approved'] and a.story.event_status[eid]=='COMPLETED'
 # Removing the actual source topic cannot be repaired from a model label.
 if index==8:
  no,_,d=apply(s,b,text,p,history('오늘 날씨가 좋네.'));assert not d['approved'] and no.story==s.story


def test_borrowed_topic_cannot_hide_a_new_unrelated_subject_or_future_offer():
 s,b=fixture_state(8);eid=s.story.active_event_id;s.final_story.discussion.scene_event_id=eid
 for text,topic in [('와, 오늘 점심 메뉴가 좋네.','지원 회사에 합격했어.'),('나도 기뻐.','내년에 회사에 합격하면 좋겠다.')]:
  p=proposal('EVENT',eid,'supported',reply='고마워. 나도 그래.')
  p.discussion=DiscussionProposal(event_progress=EventMeaning(event_id=eid,outcome_id='supported',actor='shared',evidence=text))
  a,_,d=apply(s,b,text,p,history(topic));assert not d['approved'] and a.story==s.story


@pytest.mark.parametrize('text',['나도 오늘 시험 점수가 좋아서 기뻐.','정말 오늘 점심 메뉴가 맛있어.'])
def test_recent_shared_scene_does_not_turn_an_unrelated_new_subject_into_assent(text):
 s,b=fixture_state(5);s.scene.location_id='loc_park';p=candidate(s,text,'나도 그래.')
 a,_,d=apply(s,b,text,p,history('오늘 너랑 이렇게 함께 있으니 기분이 좋네.'))
 assert not d['approved'] and a.story==s.story


@pytest.mark.parametrize('later',['다음 주에도 같이 만날래?','나중에는 산책도 할래?'])
def test_later_first_person_invitation_does_not_become_global_reported_speech(later):
 s,b=fixture_state(5);s.scene.location_id='loc_park'
 text='오늘 너와 이렇게 있으니 한결 편하고 기뻐. '+later
 a,_,d=apply(s,b,text,candidate(s,text,'응, 나도 그래. 함께 있어서 좋아.'))
 assert d['approved'] and a.story.event_results[s.story.active_event_id]=='met'


def test_future_invitation_without_current_experience_is_not_scene_completion():
 s,b=fixture_state(5);s.scene.location_id='loc_park';text='오늘 너랑 여기로 갈래'
 a,_,d=apply(s,b,text,candidate(s,text,'응, 나도 그래.'))
 assert not d['approved'] and a.story==s.story


@pytest.mark.parametrize('change',['future','forged_quote','cancelled'])
def test_graduation_keeps_prior_physical_source_boundary(change):
 s,b=fixture_state(11);eid=s.story.active_event_id
 text='서윤아, 함께 졸업식에 참석했어.'
 if change=='future':text='내일 함께 졸업식에 참석했어.'
 if change=='cancelled':text+=' 아니, 참석은 취소할게.'
 p=proposal('EVENT',eid,'shared',reply='함께 졸업식에 참석했네.')
 p.discussion=DiscussionProposal(event_progress=EventMeaning(event_id=eid,outcome_id='shared',actor='shared',evidence='만들어 낸 출처' if change=='forged_quote' else text))
 a,_,d=apply(s,b,text,p);assert not d['approved'] and a.story==s.story
