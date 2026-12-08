"""R5-LIVE regressions from synthetic actual-play inputs; no external calls."""
import pytest
from test_final_r5 import scene,run,activity,proposal
from app.services.final_project import role_evidence
from app.services.final_turn import dialogue_valid


def test_visual_joint_work_uses_both_player_and_delivered_npc_actual_work():
 s,b=scene(3);s.final_story.facts.pop('project_solution',None)
 text='저는 가게별 사진을 나란히 놓고 각 특징을 한 줄씩 붙였어요. 같이 손보니까 비교가 훨씬 잘 되네요.'
 reply='제가 맞춘 글씨 크기와 사진 배치도 함께 보면서 발표할 때 읽기 편한지 확인해요.'
 a,_,_=run(s,b,text,activity(s,'WORK',text,reply))
 assert a.final_story.facts['project_solution']
 assert a.final_story.progression[s.story.active_event_id].phase=='WORKING'
 text='함께 확인해 보니 글씨도 읽기 쉽고 사진 비교도 잘 돼요. 이대로 마무리하죠.'
 reply='자료도 함께 확인해 보니 읽기 편해서 이대로 마무리해도 좋겠어요.'
 z,_,_=run(a,b,text,activity(a,'REVIEW',text,reply))
 assert z.story.event_status[s.story.active_event_id]=='COMPLETED'
 assert z.story.active_event_id=='event_05_presentation'

@pytest.mark.parametrize('reply',['글씨 크기도 맞춰볼게요.','함께 자료를 수정할 예정이에요.','자료를 정리할게요.'])
def test_future_npc_work_does_not_mint_performed_fact(reply):
 s,b=scene(3);s.final_story.facts.pop('project_solution',None)
 text='글씨와 사진을 같이 손봐요.'
 a,_,_=run(s,b,text,activity(s,'WORK',text,reply))
 assert not a.final_story.facts.get('project_solution')

@pytest.mark.parametrize('text',['발표할 때는 제가 사례를 설명하고 서윤 씨가 전체 흐름을 이어주면 어때요?','발표 중에는 제가 자료를 보여주고 서윤 씨가 설명을 이어가요.'])
def test_performance_collaboration_is_not_project_role_reassignment(text):
 assert role_evidence(text)=={}

def test_real_project_reassignment_remains_supported():
 assert role_evidence('발표할 때는 제가 발표 담당을 맡을게요.')

def test_current_crisis_cannot_narrate_future_presentation_as_already_happening():
 s,b=scene(3);s.final_story.known_profile={'name':'김도윤'}
 assert not dialogue_valid('네, 도윤 씨 설명에 이어서 말씀드릴게요.',s,dict(action='NONE',approved=False),'',[])
 assert dialogue_valid('자료를 확인한 뒤 강의실에서 발표하면 좋겠어요.',s,dict(action='NONE',approved=False),'',[])


@pytest.mark.parametrize('text',[
 '내일 오후 두 시에 도서관에서 만나서 과제 주제를 같이 골라요. 그 약속으로 정하면 될까요?',
 '과제 주제를 의논하려고 내일 오후 두 시에 도서관에서 만나자는 뜻이에요. 저는 그때 갈 수 있어요. 서윤 씨도 그 시간 괜찮으세요?',
])
def test_new_schedule_proposal_question_and_clarified_meaning_are_not_past_queries(text):
 from app.schemas.final_discussion import MeetingTerm
 from app.services.final_discussion import update_appointment
 s,b=scene(2)
 a,reason=update_appointment(s,b,MeetingTerm(mode='PROPOSE',relative_day=1,minute=840,time_band='afternoon',location_id='loc_library',purpose='project',evidence=text),text,'actual_proposal',accepted=True)
 assert reason=='appointment_updated' and a.status=='CONFIRMED' and a.minute==840


def test_semantic_performance_roles_cannot_bypass_lexical_assignment_boundary():
 from app.schemas.final_discussion import RoleTerm
 from app.services.final_discussion import role_grounded
 text='발표할 때는 제가 사례를 설명하고 서윤 씨가 전체 흐름을 이어주면 어때요?'
 assert not role_grounded(text,RoleTerm(actor='player',task='presentation',mode='PROPOSE',evidence=text))

@pytest.mark.parametrize('text',['안녕하세요. 김도윤이라고 합니다.','안녕하세요, 김서준이라고 해요.'])
def test_greeting_self_introduction_with_omitted_subject_is_public_evidence(text):
 from app.services.final_memory import declarations
 assert declarations(text)['name'].startswith('김')

@pytest.mark.parametrize('text',['안녕하세요. 친구가 김도윤이라고 합니다.','안녕하세요. "김도윤이라고 합니다"라는 예문이에요.'])
def test_bare_introduction_does_not_disclose_third_party_or_quoted_names(text):
 from app.services.final_memory import declarations
 assert 'name' not in declarations(text)


def test_bare_hour_cannot_be_silently_invented_as_afternoon():
 from app.schemas.final_discussion import MeetingTerm,DiscussionProposal
 s,b=scene(2);text='내일 두 시에는 시간이 괜찮아요.'
 p=proposal(reply='내일 오후 두 시에 봐요.').model_copy(update={'discussion':DiscussionProposal(meeting=MeetingTerm(mode='PROPOSE',relative_day=1,minute=840,time_band='afternoon',purpose='project',evidence=text))})
 a,reply,_=run(s,b,text,p)
 assert not a.final_story.discussion.appointments
 assert '오전' in reply.content and '오후' in reply.content
