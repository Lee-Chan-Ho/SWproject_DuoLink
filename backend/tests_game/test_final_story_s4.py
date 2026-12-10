import json

import pytest

from app.schemas.common import TurnRequest
from app.schemas.game import StoredMessage
from app.services.final_context import build_messages
from app.services.final_guidance import scene_hint, scene_reply_valid
from app.services.final_turn import FinalTurnProcessor
from final_story_support import ApiPlay, fixture_state, proposal


def test_player_observations_and_natural_project_path_through_chapter_three(tmp_path):
    flow = ApiPlay(tmp_path / 's4')
    try:
        def turn(text, reply='네, 좋아요. 근처 카페로 가요. 바닐라 라테 드실래요?', **action):
            state = flow.turn(text, proposal(reply=reply, **action))
            return state, flow.trace[-1]['response']['messages'][-1]['content']

        state, _ = turn('아 안녕하세요 이번에 같은 과제하는 팀원분인가요?')
        assert state['story']['active_event_id'] == 'event_02_team_agreement'
        state, first_hint = turn('저도 이번 수업끝나고 공강시간이라서 논의해볼까요?')
        assert '자료' in first_hint and '발표' in first_hint
        state, second_hint = turn('좋아요')
        assert first_hint != second_hint
        assert not state['pending_actions']
        state, answer = turn('어 팀원 저 하고 서윤씨 이렇게 둘 아닌가요?')
        assert '3조' in answer and '이름만' not in answer
        state, answer = turn('학교 카페로 가서 과제 논의 할까요?')
        assert state['scene']['location_id'] == 'loc_classroom' and not state['pending_actions']
        assert '카페' not in answer and '라테' not in answer
        state, answer = turn('(다음 장면으로 넘어간다)')
        assert state['story']['active_event_id'] == 'event_02_team_agreement'
        assert '넘어가겠' not in answer

        state, answer = turn('저는 자료 조사를 맡을게요. 서윤 씨는 발표 쪽을 준비해요.')
        assert flow.snapshot()['chapter'] == 2 and '도서관' in answer
        assert state['scene']['location_id'] == 'loc_classroom'
        turn('그럼 도서관 갈까요?', reaction='DECLINE')
        assert not flow.get()['pending_actions']
        state, _ = turn('그럼 도서관 갈까요?')
        assert state['pending_actions'][0]['status'] == 'ACCEPTED'
        assert state['scene']['location_id'] == 'loc_classroom'
        state, _ = turn('네 좋아요')
        assert state['scene']['location_id'] == 'loc_classroom'
        state, arrival = turn('이제 출발할게요.')
        assert state['scene']['location_id'] == 'loc_library' and '도착' in arrival
        state, _ = turn('과제 주제는 이걸로 정해요.')
        assert state['story']['active_event_id'] == 'event_04_project_crisis'
        # A repaired proposal must still respect the policy's separate work evidence.
        state, _ = turn('같이 고친 발표 자료로 진행해요.')
        assert state['story']['active_event_id'] == 'event_04_project_crisis'
        state, _ = turn('제가 발표 자료 디자인을 다시 만들게요.')
        assert flow.snapshot()['confirmed_facts']['project_solution']
        state, _ = turn('같이 고친 발표 자료로 진행해요.')
        assert state['story']['active_event_id'] == 'event_05_presentation'
        state, _ = turn('같이 강의실 갈까요?')
        assert state['scene']['location_id'] == 'loc_library'
        state, _ = turn('지금 강의실로 이동할게요.')
        assert state['scene']['location_id'] == 'loc_classroom'
        flow.perform_presentation()
        turn('발표 무사히 마무리했어요. 고생했어요.')
        assert flow.snapshot()['chapter'] == 3
        assert all(step['replay'] for step in flow.trace if step['kind'] == 'turn')
    finally:
        flow.close()


@pytest.mark.parametrize('text', [
    '과제 이야기는 공강에 하자.',
    '역할은 나중에 정해요.',
    '제가 발표를 맡을까요?',
    '친구가 제가 발표를 맡을게요 라고 했어요.',
    '발표는 제가 맡지 않을래요.',
    '만약 제가 발표를 맡는다면?',
])
def test_no_project_progress_without_actual_role_evidence(text):
    state, bundle = fixture_state(1)
    from app.services.final_resolver import resolve_final
    guessed = proposal('EVENT', 'event_02_team_agreement', 'cooperative')
    assert resolve_final(state, bundle, text, guessed, [])['type'] == 'NONE'


def test_prompt_distinguishes_safe_scene_suggestions_from_player_actions():
    state, bundle = fixture_state(0)
    data = json.loads(build_messages(state, bundle, '학교 카페로 가서 과제 논의 할까요?', [], [])[1]['content'])
    assert '카페' not in data['scene_guidance']['can_suggest']
    assert not any(option['type'] in {'INVITE', 'MOVE'} for option in data['action_options'])


def test_both_models_and_fallback_are_guarded_and_repair_is_not_executed():
    state, bundle = fixture_state(1)
    request = TurnRequest(request_id='s4-repair', expected_state_version=state.state_version, message='오늘 수업이 어렵네요.')
    history = [StoredMessage(speaker='CHARACTER', character_id='character_01', content='근처 카페로 바로 가요. 바닐라 라테 드실래요?', message_id=1, turn_id='earlier', created_at='fixture')]

    class Model:
        allow_dialogue_repair = True
        calls = []

        def generate(self, messages, response_model):
            self.calls.append(json.loads(messages[1]['content']))
            if len(self.calls) == 1:
                return proposal(reply='네, 근처 카페로 가볼까요? 바닐라 라떼 드실래요?')
            return proposal('EVENT', 'event_02_team_agreement', 'cooperative', reply='카페에 도착했어요. 역할을 정했어요.')

    provider = Model()
    updated, reply, _ = FinalTurnProcessor(provider).process(state, request, bundle, history, [])
    assert len(provider.calls) == 2
    assert provider.calls[1]['event']['title'] == '팀 프로젝트 약속'
    assert provider.calls[1]['location']['id'] == updated.scene.location_id
    assert provider.calls[1]['pending'] == []
    assert '카페' not in reply.content and '라테' not in reply.content
    assert updated.story == state.story and updated.relationships == state.relationships


@pytest.mark.parametrize(('index', 'reply'), [
    (0, '그럼 바로 출발해요.'),
    (0, '이제 도착했어요.'),
    (0, '수업이 끝난 후 학교 카페에서 논의하면 될까요?'),
    (0, '학교 근처 카페로 가도 될까요?'),
    (0, '지금 강의실 바로 옆 카페에서 간단히 이야기해도 될까요?'),
    (1, '우리 둘은 이미 연인이에요.'),
    (4, '발표는 무사히 끝났어요.'),
])
def test_unconfirmed_scene_claims_are_not_rendered(index, reply):
    state, bundle = fixture_state(index)
    assert not scene_reply_valid(reply, state, bundle, {'action': 'NONE', 'approved': False}, [], '어떻게 됐어요?')


@pytest.mark.parametrize('reply', ['네 좋아요', '그렇게 해요', '좋죠', '그러면 같이 가요'])
def test_npc_offer_and_short_accept_do_not_move_player(tmp_path, reply):
    flow = ApiPlay(tmp_path / 'offer')
    try:
        flow.turn('반가워요. 같은 조라니 잘 부탁드려요.', proposal())
        flow.turn('그럼 저는 자료를 찾는 쪽을 맡겠습니다. 발표는 서윤 씨가 준비하면 어떨까요?', proposal())
        state = flow.turn('어디에서 계속 이야기하면 편할까요?', proposal(reply='카페에서 과제를 계속할까요?'))
        pending, = state['pending_actions']
        assert pending['status'] == 'PROPOSED' and pending['target_id'] == 'loc_library'
        assert '도서관' in flow.trace[-1]['response']['messages'][-1]['content']
        state = flow.turn(reply, proposal())
        pending, = state['pending_actions']
        assert pending['status'] == 'ACCEPTED' and state['scene']['location_id'] == 'loc_classroom'
        state = flow.turn('이제 출발할게요.', proposal())
        assert not state['pending_actions'] and state['scene']['location_id'] == 'loc_library'
    finally:
        flow.close()


def test_later_scene_hint_routes_through_legal_intermediate_location():
    state, bundle = fixture_state(11)
    state.scene.location_id = 'loc_office'
    hint = scene_hint(state, bundle, [])
    assert hint and '카페 쪽을 먼저 지나야' in hint
    assert state.scene.location_id == 'loc_office' and not state.pending_actions


@pytest.mark.parametrize('index', [5, 6, 7, 8, 10, 11, 16, 17])
def test_later_hints_are_dialogue_without_forced_consent(index):
    state, bundle = fixture_state(index)
    hint = scene_hint(state, bundle, [])
    assert hint and '조건' not in hint and '고백해' not in hint and '청혼해' not in hint
    assert scene_reply_valid(hint, state, bundle, {'action': 'NONE', 'approved': False}, [], '다음엔 뭘 해요?')
