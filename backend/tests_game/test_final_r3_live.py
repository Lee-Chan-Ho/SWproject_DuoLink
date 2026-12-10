"""Observed cycle00 regressions; CPU proposals are not live GPT results."""
import json
import pytest
from final_story_support import fixture_state,proposal
from test_final_discussion import suggested,req
from app.schemas.final_discussion import MeetingTerm,SceneMeaning
from app.services.final_director import FinalDirector
from app.services.final_discussion import update_appointment,advance_to_meeting
from app.services.final_context import action_options


def test_complete_greeting_evidence_survives_following_question():
 s,b=fixture_state(0)
 text='안녕하세요. 같은 교양 수업 팀이죠? 저는 지훈이라고 해요. 같이 앉아도 될까요?'
 p=proposal('EVENT','event_01_first_meeting','good_impression').model_copy(update={'discussion':suggested(action_evidence='안녕하세요.').discussion})
 after,_=FinalDirector().apply(s,req(s,text),b,p)
 assert after.story.event_status['event_01_first_meeting']=='COMPLETED'


def test_current_cooperative_event_exposes_actual_character_consent_requirement():
 s,b=fixture_state(3);s.scene.location_id='loc_library';s.final_story.facts['project_solution']=True
 event=next(x for x in action_options(s,b) if x['type']=='EVENT' and x['target_id']==s.story.active_event_id)
 positive=next(x for x in event['outcomes'] if x['id']=='supported')
 assert positive['requires_character_accept'] is True


@pytest.mark.parametrize('text,reaction,complete',[
 ('함께 수정한 자료로 문제를 해결했어요.','ACCEPT',True),
 ('함께 수정한 자료로 문제를 해결했어요.','DECLINE',False),
 ('함께 수정한 자료로 문제를 해결했나요?','ACCEPT',False),
 ('만약 함께 수정한 자료로 문제를 해결했다면?','ACCEPT',False),
])
def test_cross_event_label_recovery_requires_current_completed_evidence_and_consent(text,reaction,complete):
 s,b=fixture_state(3);s.scene.location_id='loc_library';s.final_story.facts['project_solution']=True
 eid='event_04_project_crisis'
 p=proposal('EVENT',eid,'shared').model_copy(update={'character_reaction':reaction,'discussion':suggested(action_evidence=text,event_progress=dict(event_id=eid,outcome_id='shared',actor='shared',evidence=text)).discussion})
 after,_=FinalDirector().apply(s,req(s,text),b,p)
 assert (after.story.event_status[eid]=='COMPLETED') is complete


@pytest.mark.parametrize('text',['만약 안녕하세요. 라고 말한다면?', '친구가 안녕하세요. 라고 했어요.', '"안녕하세요."라는 예문이에요.'])
def test_selected_greeting_cannot_strip_global_quote_or_hypothesis(text):
 s,b=fixture_state(0)
 p=proposal('EVENT','event_01_first_meeting','good_impression').model_copy(update={'discussion':suggested(action_evidence='안녕하세요.').discussion})
 after,_=FinalDirector().apply(s,req(s,text),b,p)
 assert after.story.event_status['event_01_first_meeting']!='COMPLETED'


@pytest.mark.parametrize('text,success',[
 ('오늘은 여기까지 하고 그때 만나요.',True),
 ('오늘은 여기까지 하고 내일 오후 3시에 만나요.',False),
 ('오늘은 여기까지 하고 모레 도서관에서 만나요.',False),
 ('오늘은 여기까지 하고 내일 카페에서 만나요.',False),
])
def test_deictic_meeting_close_uses_one_confirmed_appointment_without_changing_terms(text,success):
 s,b=fixture_state(2);s.scene.location_id='loc_classroom';t='내일 오후 두 시에 도서관에서 과제 회의를 해요.'
 a,_=update_appointment(s,b,MeetingTerm(relative_day=1,minute=840,time_band='afternoon',location_id='loc_library',purpose='project',evidence=t),t,'plan',accepted=True)
 before=s.model_dump();result=advance_to_meeting(s,b,SceneMeaning(intent='ATTEND_MEETING',evidence=text),text)
 if success:assert result=='attended_meeting' and s.scene.location_id=='loc_library' and s.final_story.day==a.day
 else:assert result=='appointment_terms_changed' and s.model_dump()==before
