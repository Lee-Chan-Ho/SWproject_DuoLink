import json

import pytest

from app.schemas.common import TurnRequest
from app.services.final_context import build_messages
from app.services.final_director import FinalDirector
from app.services.final_project import project_input
from app.services.final_turn import dialogue_valid
from final_story_support import ApiPlay, fixture_state, proposal


def test_project_discussion_persists_past_history_and_restarts_without_leaking(tmp_path):
    flow = ApiPlay(tmp_path / 'one')
    other = ApiPlay(tmp_path / 'two')
    try:
        def turn(text, reaction='ACCEPT'):
            return flow.turn(text, proposal(reaction=reaction, reply='계속 이야기해요.'))

        turn('아 안녕하세요')
        turn('음.. 저는 자료조사쪽으로 진행하고 싶어요')
        assert flow.get()['story']['active_event_id'] == 'event_02_team_agreement'
        turn('그럼 발표는 누가 진행할까요?')
        turn('좋아요 그럼 자료조사는 같이 진행하다가, 발표를 서윤씨가 하면 될거 같네요')
        assert flow.snapshot()['chapter'] == 2
        turn('우선 저희 주제부터 정해야하는데 어떻게 할까요?')
        turn('음 대학생의 일상 속 작은 행복이 좋을거 같아요')
        turn('주제 말이에요. 대학생의 일상속 작은 행복을 주제로 진행할까요?')
        assert flow.get()['story']['active_event_id'] == 'event_03_first_project'
        for i in range(5):
            turn(f'오늘 수업이 평소와 다르게 느껴졌어요 {i}.')
        flow.restart()
        turn('과제 주제가 뭐였죠?')
        data = json.loads(flow.provider.calls[-1]['prompt'][1]['content'])
        terms = data['project']['confirmed']
        assert terms['roles']['character'] == 'presentation'
        assert terms['topic'] == '대학생의 일상 속 작은 행복'
        assert terms['roles_source'] != terms['topic_source']
        assert '대학생의 일상 속 작은 행복' in flow.trace[-1]['response']['messages'][-1]['content']
        turn('발표 흐름부터 어떻게 잡으면 좋을까요?')
        assert '사례부터 골라요' in flow.trace[-1]['response']['messages'][-1]['content']
        other.turn('오늘 수업은 어때요?', proposal())
        assert '대학생의 일상 속 작은 행복' not in str(other.provider.calls[-1]['prompt'])
        turn('주제는 대학 도서관 이용 경험으로 합시다.')
        turn('오늘 기분은 어때요?')
        data = json.loads(flow.provider.calls[-1]['prompt'][1]['content'])
        assert data['project']['confirmed']['topic'] == '대학 도서관 이용 경험'
        assert flow.get()['scene']['location_id'] == 'loc_classroom'
    finally:
        flow.close()
        other.close()


@pytest.mark.parametrize('utterance', [
    '만약 제가 자료조사 하고 서윤씨가 발표하면?',
    '친구가 저는 자료조사로 하고 서윤씨가 발표로 하죠 라고 했어.',
    '저는 자료조사로 안 하고 서윤씨도 발표하지 않아요.',
    '그럼 발표는 누가 진행할까요?',
])
def test_non_commitments_do_not_assign_roles(utterance):
    state, _ = fixture_state(1)
    assert not project_input(state, utterance, []).roles


def test_consent_and_role_perspective_are_independent_of_generated_reply():
    state, bundle = fixture_state(1)
    message = '저는 자료조사로 하고 서윤씨가 발표로 하죠.'
    request = TurnRequest(request_id='roles', expected_state_version=state.state_version, message=message)
    declined, _ = FinalDirector().apply(state, request, bundle, proposal(reaction='DECLINE', reply='역할을 정했어요.'))
    assert declined.story == state.story and not declined.final_story.project.confirmed.roles
    after, _ = FinalDirector().apply(state, request, bundle, proposal())
    assert after.final_story.project.confirmed.roles == {'player': 'research', 'character': 'presentation'}
    diagnostic = dict(action='NONE', approved=False)
    assert not dialogue_valid('저는 자료조사를 맡을게요.', after, diagnostic, '', [])
    assert not dialogue_valid('민준이랑 이야기하고 싶어요.', after, diagnostic, '', [])
    assert not dialogue_valid('서윤 씨는 어떤 생각이에요?', after, diagnostic, '', [])
    assert dialogue_valid('저는 발표를 맡을게요.', after, diagnostic, '', [])
    assert '민준' not in str(build_messages(state, bundle, '안녕하세요', [], []))


def test_pending_role_is_not_attributed_to_the_character():
    state, bundle = fixture_state(1)
    request = TurnRequest(request_id='preference', expected_state_version=state.state_version,
                          message='저는 자료 조사 쪽으로 하고 싶어요.')
    after, _ = FinalDirector().apply(state, request, bundle, proposal())
    assert after.final_story.project.proposed_roles == {'player': 'research'}
    diagnostic = dict(action='NONE', approved=False)
    assert not dialogue_valid('자료 조사 부분은 제가 맡고 발표는 서윤이 진행하면 될 것 같아요.', after, diagnostic, '', [])
    assert not dialogue_valid('저는 자료조사를 맡을게요.', after, diagnostic, '', [])


def test_topic_question_without_previous_evidence_is_only_a_proposal():
    state, bundle = fixture_state(2)
    req = TurnRequest(request_id='subject', expected_state_version=state.state_version,
                      message='학교 축제의 의미를 주제로 진행할까요?')
    pending, _ = FinalDirector().apply(state, req, bundle, proposal())
    assert pending.final_story.project.proposed_topic == '학교 축제의 의미'
    assert pending.final_story.project.confirmed.topic is None
    assert pending.story == state.story
