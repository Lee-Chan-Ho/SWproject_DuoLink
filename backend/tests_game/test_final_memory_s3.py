"""S3 recall is computed from authorized session records instead of model prose."""
import pytest

from app.schemas.common import TurnRequest
from app.schemas.final_state import SharedPromise
from app.schemas.game import ChatMessage
from app.schemas.story_ai import StoredMemory
from app.services.final_memory import story_recall
from app.services.final_turn import FinalTurnProcessor
from final_story_support import fixture_state, proposal


def late_story():
    state, bundle = fixture_state(17)
    story = state.final_story
    story.known_profile = {'name': '서진', 'major': '건축학', 'career_goal': '기록 연구원'}
    story.disclosure_sources = {key: 'original' for key in story.known_profile}
    story.facts.update(project_solution=True, future_agreed=True)
    story.future_records = [{'request_id': 'future-1', 'result': 'AGREED'}]
    state.story.event_status['event_17_shared_future'] = 'COMPLETED'
    state.story.event_results['event_17_shared_future'] = 'future_agreed'
    state.story.event_status['event_04_project_crisis'] = 'COMPLETED'
    state.story.event_results['event_04_project_crisis'] = 'supported'
    story.promises = {
        'first': SharedPromise(accepted=True, target_id='loc_cafe', status='FULFILLED', created_day=2, deadline=3),
        'second': SharedPromise(accepted=True, target_id='loc_library', status='CANCELLED', created_day=3, deadline=4),
        'third': SharedPromise(accepted=False, target_id='loc_park', status='PROPOSED', created_day=4, deadline=5),
    }
    return state, bundle


@pytest.mark.parametrize('question,want', [
    ('제 이름은 뭐였죠?', '서진'),
    ('제 전공은 뭐였죠?', '건축학'),
    ('제 희망 진로가 뭐였죠?', '기록 연구원'),
    ('내 진로를 기억해?', '기록 연구원'),
    ('학기 초에 팀 프로젝트가 어려웠을 때 우린 뭘 같이 했지?', '발표 자료를 수정'),
    ('학기 초 발표 준비가 막혔을 때 내가 어떤 도움을 줬는지 기억나?', '발표 자료를 수정'),
    ('우리가 카페 얘기를 했을 때 실제로 지킨 약속이 뭐였지?', '실제로 함께 갔'),
    ('카페에 같이 가기로 한 약속, 실제로 함께 갔었지?', '실제로 함께 갔'),
    ('도서관에 가기로 했던 약속을 기억해?', '취소'),
    ('공원에 가자고 한 약속 기억나?', '제안만'),
    ('지금 우리 어떤 사이인지 기억나?', '연인 사이'),
    ('우리 지금 연인 사이 맞지?', '연인 사이'),
    ('예전에 우리 사귄 적이 있었어?', '전에 실제로 사귄 기록'),
    ('앞으로 함께할 미래에 관해 우리 실제로 어떤 합의를 했지?', '결혼 계획'),
    ('우리 미래와 결혼에 대해 함께 준비하기로 한 거 기억나?', '결혼 계획'),
    ('파리 여행을 약속한 적이 있었는지 기억나?', '기록이 없어'),
    ('우리 둘이 학기 중에 같이 파리 여행을 다녀온 적이 있었지?', '기록이 없어'),
    ('우리 서울에 가기로 했던 약속 기억나?', '기록이 없어'),
    ('우리 같이 지하철 타고 남산에 갔었지?', '기록이 없어'),
    ('만약 우리가 예전에 여행을 했다면 기억나?', '기록이 없어'),
    ('친구가 같이 여행했다고 말했는데 기억나?', '기록이 없어'),
    ('"같이 과제를 했어"라는 예시 기억나?', '기록이 없어'),
    ('우리가 같이 안 갔던 여행 기억나?', '기록이 없어'),
])
def test_recall_uses_only_the_matching_confirmed_records(question, want):
    state, bundle = late_story()
    assert want in story_recall(state, question, [], bundle)


def test_latest_recall_and_no_private_profile():
    state, bundle = late_story()
    state.final_story.known_profile['name'] = '수빈'
    state.final_story.disclosure_sources['name'] = 'new'
    state.final_story.profile.name = '비공개 이름'
    before = story_recall(state, '제 이름 기억해요?', [], bundle)
    assert '수빈' in before and '서진' not in before and '비공개' not in before
    other, _ = fixture_state(0)
    other.final_story.profile.name = '다른 비밀'
    assert '다른 비밀' not in story_recall(other, '제 이름 기억해요?', [], bundle)
    assert story_recall(state, '친구 이름 기억해요?', [], bundle) is None
    food = [StoredMemory(fact_type='favorite_food', content='제가 좋아하는 음식은 파스타예요', source_message_id=8)]
    assert '파스타' in story_recall(state, '제가 좋아하는 음식은 뭐였죠?', food, bundle)


def test_revoked_future_and_current_relationship_are_not_historical_agreement():
    state, bundle = late_story()
    state.final_story.future_records.append({'request_id': 'future-2', 'result': 'REVOKED'})
    state.final_story.facts['future_agreed'] = False
    state.relationships[state.scene.character_id].status = 'BROKEN_UP'
    assert '철회' in story_recall(state, '우리 미래 계획에 합의했던 거 기억나?', [], bundle)
    assert '헤어진 사이' in story_recall(state, '우리 지금 어떤 사이야?', [], bundle)
    assert '실제로 사귄' in story_recall(state, '예전에 우리 사귄 적이 있었어?', [], bundle)


def test_recall_does_not_reuse_generated_history_or_mutate_the_game():
    state, bundle = late_story()
    class NeverGenerate:
        def generate(self, *args, **kwargs):
            raise AssertionError('Recall must not generate story facts')
    processor = FinalTurnProcessor(NeverGenerate())
    history = [ChatMessage(speaker='CHARACTER', character_id=state.scene.character_id,
                           content='파리 여행을 했어. 밤새 코드를 짰고 헤어졌어.')] * 12
    for question in ['파리 여행을 약속한 적이 있었는지 기억나?', '제 희망 진로가 뭐였죠?',
                     '우리 미래와 결혼에 대해 함께 준비하기로 한 거 기억나?']:
        request = TurnRequest(request_id='r', expected_state_version=state.state_version, message=question)
        after, reply, memory = processor.process(state, request, bundle, history, [])
        assert after.state_version == state.state_version + 1
        assert after.model_dump(exclude={'state_version'}) == state.model_dump(exclude={'state_version'})
        assert '파리 여행을 했어' not in reply.content and not memory


def test_mixed_recall_and_invitation_uses_director_consent():
    state, bundle = fixture_state(2)
    state.scene.location_id = 'loc_library'
    state.final_story.known_profile = {'name': '도현'}
    state.final_story.disclosure_sources = {'name': 'name-1'}
    class Reject:
        def generate(self, messages, response_model):
            assert '같이 카페 갈래요?' in messages[-1]['content']
            assert '제 이름' not in messages[-1]['content']
            return proposal('INVITE', 'loc_cafe', reaction='DECLINE')
    class Accept:
        def generate(self, messages, response_model):
            return proposal('INVITE', 'loc_cafe', reaction='ACCEPT')
    request = TurnRequest(request_id='mixed', expected_state_version=state.state_version,
                          message='제 이름 기억해요? 그리고 같이 카페 갈래요?')
    for provider, allowed in [(Reject(), False), (Accept(), True)]:
        after, reply, _ = FinalTurnProcessor(provider).process(state, request, bundle, [], [])
        assert bool(after.pending_actions) == allowed
        assert after.scene.location_id == state.scene.location_id
        assert '도현' in reply.content


@pytest.mark.parametrize('text', ['같이 카페 갈래요?', '나랑 결혼해 줄래?', '서로의 미래를 함께 준비하자.',
                                 '오늘 수업 어때요?', '네 예전 연애 이야기를 들려줄래요.', '발표를 마쳤어 함께 고생했어.'])
def test_normal_dialogue_and_actions_are_not_intercepted(text):
    state, bundle = late_story()
    assert story_recall(state, text, [], bundle) is None
