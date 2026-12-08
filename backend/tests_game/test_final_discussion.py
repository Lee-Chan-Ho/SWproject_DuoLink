"""Semantic test doubles exercise authorization, never actual NLP/model quality."""
import json
from dataclasses import replace
import pytest
from fastapi.testclient import TestClient
from app.schemas.common import TurnRequest
from app.schemas.final_discussion import DiscussionProposal, RoleTerm, MeetingTerm, OfferReference, SceneMeaning
from app.services.final_discussion import role_grounded,update_appointment,apply_player,register_offers,advance_to_meeting
from app.services.final_director import FinalDirector
from app.services.final_turn import FinalTurnProcessor
from app.services.final_context import build_messages,constrained_proposal
from app.services.openai_provider import strict_schema
from app.schemas.game import StoredMessage
from final_story_support import fixture_state,proposal
from validation_support import settings,verifier


def sem(**kwargs):return DiscussionProposal.model_validate(kwargs)
def suggested(reply='서로 생각을 나눠 봐요.',**kwargs):
    return proposal(reply=reply).model_copy(update={'discussion':sem(**kwargs)})
def req(state,text,key='case'):
    return TurnRequest(request_id=key,expected_state_version=state.state_version,message=text)


@pytest.mark.parametrize('text,actor,task',[
    ('전 자료조사 맡을게요.','player','research'),('자료 찾는 건 제가 할게요.','player','research'),
    ('저는 조사 쪽으로 할래요.','player','research'),('발표는 서윤씨가 하면 어떨까요?','character','presentation'),
    ('아까 제가 조사하고 서윤씨가 발표하기로 했잖아요.','player','research'),
    ('아까 제가 조사하고 서윤씨가 발표하기로 했잖아요.','character','presentation'),
    ('원고 정리는 제가 담당하겠습니다.','player','writing'),('표지는 서윤씨가 맡아 주세요.','character','design'),
])
def test_role_semantics_have_independent_subject_and_task_evidence(text,actor,task):
    term=RoleTerm(actor=actor,task=task,mode='PROPOSE' if '?' in text else 'DECLARE',evidence=text)
    assert role_grounded(text,term)
    wrong=term.model_copy(update={'actor':'character' if actor=='player' else 'player'})
    assert not role_grounded(text,wrong)


@pytest.mark.parametrize('text',[
    '만약 제가 조사하면 어떨까요?', '친구가 저는 자료조사를 맡는다고 했어.',
    '저는 자료조사를 맡지 않아요.', '저는 자료조사를 안 할게요.',
    '"저는 자료조사를 맡을게요"라는 예문이에요.', '제가 조사를 맡을까요?',
    '자료조사 맡는 건 싫어요.', '서윤씨가 발표하는 건 거절할게요.',
])
def test_selected_positive_quote_cannot_hide_negation_or_questions(text):
    term=RoleTerm(actor='player',task='research',mode='DECLARE',evidence='자료조사' if '자료조사' in text else text)
    assert not role_grounded(text,term)


class Queue:
    supports_discussion=True
    context=16384
    history_turns=12
    def __init__(self):self.next=None;self.calls=[]
    def generate(self,messages,response_model=None):
        self.calls.append(messages)
        return self.next


class Play:
    def __init__(self,path):
        from app.main import create_app
        self.provider=Queue();self.path=path
        self.factory=lambda:create_app(path/'game.sqlite3',story_mode='director',provider=self.provider,
            media_settings=replace(settings(path),generation_enabled=False),session_verifier=verifier(),enable_final_api=True)
        self.client=TestClient(self.factory());self.client.__enter__()
        created=self.client.post('/api/sessions',json={'world_id':'duolink_final','profile':{'name':'설정만의이름','major':'비공개전공'}}).json()
        self.sid=created['state']['session_id'];self.token=created['session_token'];self.headers={'Authorization':'Bearer '+self.token}
    def state(self):return self.client.app.state.game_store.get_state(self.sid,self.token)
    def turn(self,text,p=None):
        self.provider.next=p or proposal(reply='그 이야기는 더 듣고 싶어요.')
        body=dict(request_id='turn_'+str(self.state().state_version),expected_state_version=self.state().state_version,message=text)
        url='/api/sessions/'+self.sid+'/turns'
        response=self.client.post(url,json=body,headers=self.headers);assert response.status_code==200,response.text
        calls=len(self.provider.calls)
        replay=self.client.post(url,json=body,headers=self.headers)
        assert replay.json()==response.json() and len(self.provider.calls)==calls
        return response.json()
    def close(self):self.client.__exit__(None,None,None)
    def restart(self):
        before=self.state().model_dump();self.close();self.client=TestClient(self.factory());self.client.__enter__()
        assert self.state().model_dump()==before


def roles_ready(flow):
    flow.turn('아 안녕하세요 저는 지호라고 해요',proposal(reply='만나서 반가워요.'))
    text='전 자료조사 맡을게요.';reply='네, 저는 발표를 맡을게요.'
    flow.turn(text,suggested(reply,roles=[dict(actor='player',task='research',mode='DECLARE',evidence=text)],
        offers=[dict(kind='roles',roles=[dict(actor='character',task='presentation',mode='DECLARE',evidence='저는 발표를 맡을게요.')],commit=True,evidence=reply)]))
    assert flow.state().final_story.project.confirmed.roles=={'player':'research','character':'presentation'}
    assert flow.state().story.event_status['event_02_team_agreement']=='COMPLETED'
    assert flow.state().final_story.chapter==2


def test_multiturn_character_topic_and_roles_persist_restart_and_isolate(tmp_path):
    flow=Play(tmp_path/'one');other=Play(tmp_path/'two')
    try:
        roles_ready(flow)
        text='이번 과제 방향으로 어떤 생각이 있어요?';topic='일상 속 브랜드가 주는 인상'
        reply=f'{topic}을 주제로 이야기해 볼까요?'
        flow.turn(text,suggested(reply,offers=[dict(kind='topic',topic=topic,evidence=reply)]))
        assert flow.state().final_story.project.confirmed.topic is None
        offer=flow.state().final_story.discussion.offers[-1]
        text='그걸로 할까요?'
        flow.turn(text,suggested('좋아요. 그 주제의 사례를 골라 봐요.',reference=dict(kind='topic',offer_id=offer.offer_id,intent='ACCEPT',evidence=text)))
        assert flow.state().final_story.project.confirmed.topic==topic
        # Agreement at the classroom does not bypass E03's actual location.
        assert flow.state().story.active_event_id=='event_03_first_project'
        for i in range(16):flow.turn(f'오늘 수업의 인상은 조금 달랐어요 {i}.')
        flow.restart()
        calls=len(flow.provider.calls);answer=flow.turn('과제 주제가 뭐였죠?')
        assert topic in answer['messages'][-1]['content'] and len(flow.provider.calls)==calls
        assert other.state().final_story.project.confirmed.topic is None
        assert flow.state().final_story.known_profile['name']=='지호'
        assert '비공개전공' not in json.dumps(flow.provider.calls[-1],ensure_ascii=False)
        assert len(json.loads(flow.provider.calls[-1][1]['content'])['history'])==24
    finally:flow.close();other.close()


def test_discarded_draft_never_registers_its_character_offer():
    state,bundle=fixture_state(0)
    class Repairs(Queue):
        allow_dialogue_repair=True
        def generate(self,messages,response_model=None):
            self.calls.append(messages)
            if len(self.calls)==1:
                return suggested('민준 씨, 커피 향이 주제예요.',offers=[dict(kind='topic',topic='커피 향',evidence='커피 향이 주제예요.')])
            return proposal(reply='오늘 수업을 같이 듣게 돼 반가워요.')
    queue=Repairs();after,reply,_=FinalTurnProcessor(queue).process(state,req(state,'수업은 어떤가요?'),bundle,[],[])
    assert len(queue.calls)==2 and not after.final_story.discussion.offers and after.final_story.project.proposed_topic is None
    assert '민준' not in reply.content


@pytest.mark.parametrize('accept,expected', [('좋아요.','ACCEPTED'),('그걸로 할까요?','ACCEPTED'),('그렇게 해요.','ACCEPTED'),('아까 말한 대로 하죠.','ACCEPTED'),('아니요, 다른 걸로 해요.','DECLINED')])
def test_short_reference_targets_only_delivered_offer(accept,expected):
    state,bundle=fixture_state(1);text='동네 상점의 간판을 주제로 정할까요?'
    semantic=sem(offers=[dict(kind='topic',topic='동네 상점의 간판',evidence=text)])
    register_offers(state,bundle,semantic,text,'offer-source')
    history=[StoredMessage(message_id=1,turn_id='offer-source',speaker='CHARACTER',character_id='character_01',content=text,created_at='test')]
    changes,notes=apply_player(state,bundle,sem(reference=dict(kind='topic',intent='ACCEPT' if expected=='ACCEPTED' else 'DECLINE',evidence=accept)),accept,'accept','ACCEPT',history)
    assert state.final_story.discussion.offers[-1].status==expected
    assert state.final_story.project.confirmed.topic==('동네 상점의 간판' if expected=='ACCEPTED' else None)


def test_ambiguous_acceptance_and_guessed_offer_do_not_commit():
    state,bundle=fixture_state(1)
    speech='저는 발표를 맡을게요. 과제 주제는 간판의 인상으로 할까요?'
    register_offers(state,bundle,sem(offers=[dict(kind='roles',roles=[dict(actor='character',task='presentation',evidence='저는 발표를 맡을게요.')],evidence='저는 발표를 맡을게요.'),dict(kind='topic',topic='간판의 인상',evidence='과제 주제는 간판의 인상으로 할까요?')]),speech,'source')
    history=[StoredMessage(message_id=1,turn_id='source',speaker='CHARACTER',character_id='character_01',content=speech,created_at='test')]
    changes,notes=apply_player(state,bundle,sem(reference=dict(intent='ACCEPT',evidence='좋아요')), '좋아요','accept','ACCEPT',history)
    assert not changes and 'ambiguous_offer' in notes and state.final_story.project.confirmed.topic is None
    changes,_=apply_player(state,bundle,sem(reference=dict(offer_id='other-session-offer',kind='topic',intent='ACCEPT',evidence='좋아요')), '좋아요','guess','ACCEPT',history)
    assert not changes


@pytest.mark.parametrize('minute,offset,location,accepted',[(780,1,'loc_cafe',True),(840,1,'loc_cafe',False),(780,2,'loc_cafe',False),(780,1,'loc_office',False)])
def test_appointment_slots_are_validated_not_just_quote_presence(minute,offset,location,accepted):
    state,bundle=fixture_state(2);text='내일 오후 1시에 카페에서 과제 회의를 합시다.'
    term=MeetingTerm(relative_day=offset,minute=minute,location_id=location,purpose='project',evidence=text)
    appointment,reason=update_appointment(state,bundle,term,text,'schedule',accepted=True)
    assert bool(appointment)==accepted
    if accepted:
        assert appointment.day==state.final_story.day+1 and appointment.minute==780 and appointment.status=='CONFIRMED'
        assert state.scene.location_id!='loc_cafe' and not state.pending_actions
        day=appointment.day;state.final_story.day+=4
        assert appointment.day==day


def test_next_meeting_advances_time_without_teleport_or_event_reward():
    state,bundle=fixture_state(2);before_location=state.scene.location_id;before_story=state.story.model_copy(deep=True)
    text='내일 오후 1시에 카페에서 과제 회의를 합시다.'
    appointment,_=update_appointment(state,bundle,MeetingTerm(relative_day=1,minute=780,location_id='loc_cafe',purpose='project',evidence=text),text,'schedule',accepted=True)
    day=appointment.day
    assert advance_to_meeting(state,bundle,SceneMeaning(intent='NEXT_MEETING',evidence='좋아요'),'좋아요')=='scene_intent_unclear'
    text='그럼 내일 약속한 만남으로 이어가요.'
    assert advance_to_meeting(state,bundle,SceneMeaning(intent='NEXT_MEETING',evidence=text),text)=='next_meeting_ready'
    assert state.final_story.day==day and state.scene.location_id==before_location and state.story==before_story


def test_new_semantic_structured_output_and_capabilities_are_bounded():
    from test_openai_provider import audit_schema
    state,bundle=fixture_state(0)
    messages=build_messages(state,bundle,'수업 끝나고 도서관 가서 의논할까요?',[],[],16384,semantic=True,history_turns=12)
    data=json.loads(messages[1]['content'])
    assert 'discussion_state' in data and data['discussion_state']['game_day']==state.final_story.day
    assert not any(x['type']=='PROPOSE' for x in data['action_options'])
    audit_schema(strict_schema(constrained_proposal(messages)))


@pytest.mark.parametrize('text',[
    '수업 끝나고 도서관 가서 주제에 대해서 의논할까요?',
    '그럼 도서관에서 같이 과제 준비할까요?',
    '자료를 찾아야 하니 함께 도서관 가요.',
])
def test_varied_library_invites_need_agreement_then_departure(text):
    state,bundle=fixture_state(2);state.scene.location_id='loc_classroom'
    semantic=sem(movement=dict(intent='INVITE',location_id='loc_library',evidence=text))
    p=suggested('도서관에 같이 가요.',**semantic.model_dump())
    after,_=FinalDirector().apply(state,req(state,text,'invite'),bundle,p)
    assert after.scene.location_id=='loc_classroom' and after.pending_actions[0].status=='ACCEPTED'
    depart='그러면 지금 출발하죠.'
    after,_=FinalDirector().apply(after,req(after,depart,'depart'),bundle,suggested(movement=dict(intent='DEPART',location_id='loc_library',evidence=depart)))
    assert after.scene.location_id=='loc_library' and not after.pending_actions


@pytest.mark.parametrize('text,intent,target',[
    ('내일 도서관에 가요.','DEPART','loc_library'),('만약 도서관에 같이 간다면?','INVITE','loc_library'),
    ('친구가 도서관 같이 가자고 했어요.','INVITE','loc_library'),
    ('지금 카페로 출발하죠.','DEPART','loc_cafe'),('지금 도서관으로 출발하죠.','DEPART','loc_library'),
    ('도서관에 가지 않을래요.','INVITE','loc_library'),
])
def test_semantic_location_words_do_not_grant_movement(text,intent,target):
    state,bundle=fixture_state(2);state.scene.location_id='loc_classroom';before=state.model_dump()
    after,_=FinalDirector().apply(state,req(state,text),bundle,suggested(movement=dict(intent=intent,location_id=target,evidence=text)))
    assert after.scene.location_id==state.scene.location_id and state.model_dump()==before
    assert not after.pending_actions


def test_character_movement_offer_short_accept_refusal_and_no_forced_arrival():
    state,bundle=fixture_state(2);state.scene.location_id='loc_classroom'
    speech='도서관에 같이 갈까요?'
    register_offers(state,bundle,sem(offers=[dict(kind='movement',location_id='loc_library',evidence=speech)]),speech,'offer')
    history=[StoredMessage(message_id=1,turn_id='offer',speaker='CHARACTER',character_id='character_01',content=speech,created_at='test')]
    accepted,_=FinalDirector().apply(state,req(state,'좋죠','accept'),bundle,suggested(movement=dict(intent='ACCEPT',location_id='loc_library',evidence='좋죠')),history)
    assert accepted.pending_actions[0].status=='ACCEPTED' and accepted.scene.location_id=='loc_classroom'
    cancelled,_=FinalDirector().apply(accepted,req(accepted,'그 약속은 취소할게요.','cancel'),bundle,suggested(movement=dict(intent='CANCEL',location_id='loc_library',evidence='그 약속은 취소할게요.')),history)
    assert not cancelled.pending_actions and cancelled.scene.location_id=='loc_classroom'


def test_calendar_anchor_survives_event_day_change_and_requires_explicit_amendment():
    state,bundle=fixture_state(1)
    state.final_story.day=0
    speech='내일 오후 1시에 카페에서 과제 회의를 합시다.'
    term=MeetingTerm(relative_day=1,minute=780,location_id='loc_cafe',purpose='project',evidence=speech)
    first,_=update_appointment(state,bundle,term,speech,'schedule',accepted=True)
    assert first.day==1
    state.final_story.day=1;state.final_story.chapter=2
    reminder='아까 내일 오후 1시 카페에서 만나기로 정했죠.'
    repeat=MeetingTerm(appointment_id=first.appointment_id,relative_day=1,minute=780,location_id='loc_cafe',evidence=reminder)
    second,_=update_appointment(state,bundle,repeat,reminder,'reminder',accepted=True)
    assert second.day==1
    change='회의를 내일 오후 2시로 변경해요.'
    amended,_=update_appointment(state,bundle,MeetingTerm(appointment_id=second.appointment_id,mode='AMEND',relative_day=1,minute=840,evidence=change),change,'amend',accepted=True)
    assert amended.day==2 and amended.minute==840


def test_future_appointment_does_not_unlock_place_or_skip_required_roles():
    state,bundle=fixture_state(1)
    state.final_story.day=0
    text='내일 오후 1시에 카페에서 과제 회의를 합시다.'
    appointment,_=update_appointment(state,bundle,MeetingTerm(relative_day=1,minute=780,location_id='loc_cafe',purpose='project',evidence=text),text,'schedule',accepted=True)
    assert appointment and state.final_story.chapter==1
    close='그럼 내일 약속한 만남으로 이어가요.'
    assert advance_to_meeting(state,bundle,SceneMeaning(intent='NEXT_MEETING',evidence=close),close)=='required_agreement_unfinished'
    assert state.final_story.day==0 and state.scene.location_id=='loc_classroom'


def test_role_amendment_requires_fresh_consent_from_correct_actor():
    state,bundle=fixture_state(1)
    state.final_story.project.confirmed.roles={'player':'research','character':'presentation'}
    state.final_story.discussion.role_commitments={'player':'p','character':'c'}
    text='발표는 제가 맡을까요?'
    changes,_=apply_player(state,bundle,sem(roles=[dict(actor='player',task='presentation',mode='PROPOSE',evidence=text)]),text,'proposal','ACCEPT',[])
    assert not changes and state.final_story.project.confirmed.roles['player']=='research'
    assert 'player' not in state.final_story.discussion.role_commitments


def test_topic_cancel_then_new_topic_without_replaying_event_reward():
    state,bundle=fixture_state(2);state.final_story.project.confirmed.topic='동네 간판'
    ledger=list(state.final_story.reward_ledger)
    cancel='그 주제는 취소할게요.'
    changes,_=apply_player(state,bundle,sem(topic=dict(value=None,mode='CANCEL',evidence=cancel)),cancel,'cancel','ACCEPT',[])
    assert state.final_story.project.confirmed.topic is None
    text='이번에는 통학 경험을 주제로 정해요.'
    changes,_=apply_player(state,bundle,sem(topic=dict(value='통학 경험',mode='SET',evidence=text)),text,'new','ACCEPT',[])
    assert changes=={'topic'} and state.final_story.project.confirmed.topic=='통학 경험'
    assert state.final_story.reward_ledger==ledger


def test_appointment_cancellation_completion_and_session_restart(tmp_path):
    flow=Play(tmp_path/'play')
    try:
        roles_ready(flow)
        text='내일 오후 1시에 카페에서 과제 회의를 합시다.'
        flow.turn(text,suggested('그 시간과 장소에서 과제를 논의해요.',meeting=dict(relative_day=1,minute=780,location_id='loc_cafe',purpose='project',evidence=text)))
        appointment=flow.state().final_story.discussion.appointments[-1]
        assert appointment.status=='CONFIRMED'
        flow.restart();calls=len(flow.provider.calls)
        answer=flow.turn('우리 회의는 언제 어디서 만나기로 했죠?')
        assert '13:00' in answer['messages'][-1]['content'] and len(flow.provider.calls)==calls
        text='그 회의 약속은 취소할게요.'
        flow.turn(text,suggested('그 약속은 취소해요.',meeting=dict(appointment_id=appointment.appointment_id,mode='CANCEL',evidence=text)))
        assert flow.state().final_story.discussion.appointments[-1].status=='CANCELLED'
    finally:flow.close()


def test_opt_in_debug_records_final_proposal_and_redacts_auth_and_profile(tmp_path,monkeypatch):
    root=tmp_path/'play';root.mkdir()
    monkeypatch.setenv('DUOLINK_FINAL_DEBUG','1');monkeypatch.setenv('DUOLINK_VALIDATION_RUNTIME',str(root))
    flow=Play(root)
    try:
        roles_ready(flow)
        rows=[json.loads(line) for line in (root/'turn-debug.jsonl').read_text(encoding='utf-8').splitlines()]
        assert {'turn_start','model_input','model_output','normalized_proposal','director','final_reply','turn_end'}<=set(r['kind'] for r in rows)
        assert all('request_id' in r and 'session_ref' in r and 'call_index' in r for r in rows)
        text=json.dumps(rows,ensure_ascii=False)
        assert flow.token not in text and flow.sid not in text and '설정만의이름' not in text and '비공개전공' not in text and '지호' not in text
    finally:flow.close()


def test_debug_off_has_no_trace_file(tmp_path):
    flow=Play(tmp_path/'play')
    try:
        roles_ready(flow)
        assert not (tmp_path/'play/turn-debug.jsonl').exists()
    finally:flow.close()


@pytest.mark.parametrize('text',[
    '회의가 내일 오후 1시였나요?', '오후 1시가 무슨 뜻인가요?',
    '내가 발표 담당인지 알려주세요.', '자료조사 말고 다른 걸 할래요.',
])
def test_information_questions_or_exclusion_cannot_be_relabelled_as_commitment(text):
    state,bundle=fixture_state(2)
    if '시' in text:
        a,_=update_appointment(state,bundle,MeetingTerm(relative_day=1,minute=780,evidence=text),text,'bad',accepted=True)
        assert a is None
    else:
        assert not role_grounded(text,RoleTerm(actor='player',task='presentation' if '발표' in text else 'research',mode='DECLARE',evidence=text))


def test_declining_character_does_not_confirm_role_pair():
    state,bundle=fixture_state(1)
    state.final_story.project.proposed_roles={'character':'presentation'}
    state.final_story.discussion.role_commitments={'character':'old-offer'}
    text='전 자료조사를 맡을게요.'
    changes,_=apply_player(state,bundle,sem(roles=[dict(actor='player',task='research',mode='DECLARE',evidence=text)]),text,'declared','DECLINE',[])
    assert not changes and not state.final_story.project.confirmed.roles


def test_appointment_restatement_is_not_a_duplicate_and_unaccepted_change_preserves_original():
    state,bundle=fixture_state(2);text='내일 오후 1시에 카페에서 과제 회의를 합시다.'
    term=MeetingTerm(relative_day=1,minute=780,location_id='loc_cafe',purpose='project',evidence=text)
    original,_=update_appointment(state,bundle,term,text,'first',accepted=True)
    again,_=update_appointment(state,bundle,term,text,'again',accepted=True)
    assert original.appointment_id==again.appointment_id and len(state.final_story.discussion.appointments)==1
    change='회의 시간을 오후 2시로 변경해요.'
    candidate,_=update_appointment(state,bundle,MeetingTerm(appointment_id=original.appointment_id,mode='AMEND',minute=840,evidence=change),change,'change',accepted=False)
    assert original.minute==780 and original.status=='CONFIRMED'
    assert candidate.minute==840 and candidate.status=='PROPOSED'


def test_meeting_completion_requires_actual_day_and_location():
    state,bundle=fixture_state(2);text='내일 오후 1시에 카페에서 과제 회의를 합시다.'
    a,_=update_appointment(state,bundle,MeetingTerm(relative_day=1,minute=780,location_id='loc_cafe',purpose='project',evidence=text),text,'schedule',accepted=True)
    complete='오늘 과제 회의를 마쳤어요.';term=MeetingTerm(appointment_id=a.appointment_id,mode='COMPLETE',evidence=complete)
    result,_=update_appointment(state,bundle,term,complete,'finish')
    assert result is None and a.status=='CONFIRMED'
    state.final_story.day=a.day;state.scene.location_id=a.location_id
    result,_=update_appointment(state,bundle,term,complete,'finish')
    assert result.status=='COMPLETED'


def test_ended_story_never_gets_a_new_offer():
    state,bundle=fixture_state(13)
    state.story.ending_id='BAD';state.story.active_event_id=None
    state.relationships[state.scene.character_id].status='BROKEN_UP'
    for key,value in list(state.story.event_status.items()):
        if value=='ACTIVE':state.story.event_status[key]='LOCKED'
    text='카페에 같이 갈까요?'
    assert not register_offers(state,bundle,sem(offers=[dict(kind='movement',location_id='loc_cafe',evidence=text)]),text,'ended')
    assert not state.pending_actions and not state.final_story.discussion.offers


def test_same_request_id_in_two_sessions_cannot_alias_an_offer():
    state,bundle=fixture_state(1);other=state.model_copy(deep=True);other.session_id='independent-session'
    text='동네의 간판을 주제로 정할까요?';semantic=sem(offers=[dict(kind='topic',topic='동네의 간판',evidence=text)])
    register_offers(state,bundle,semantic,text,'same-request')
    register_offers(other,bundle,semantic,text,'same-request')
    assert state.final_story.discussion.offers[0].offer_id!=other.final_story.discussion.offers[0].offer_id


@pytest.mark.parametrize('value',['0','16','not-an-int'])
def test_openai_history_budget_rejects_unbounded_configuration(monkeypatch,value):
    from app.services.openai_provider import OpenAIProvider,OpenAIConfigurationError
    monkeypatch.setenv('DUOLINK_OPENAI_HISTORY_TURNS',value)
    with pytest.raises(OpenAIConfigurationError):OpenAIProvider(api_key='offline-not-a-real-key')


def test_character_relative_date_uses_the_generation_day_not_a_later_event_day():
    from app.services.final_director import finalize_character_offers
    state,bundle=fixture_state(2);state.final_story.day=1
    text='내일 오후 1시에 카페에서 과제 회의를 할까요?'
    semantic=sem(offers=[dict(kind='meeting',meeting=dict(relative_day=1,minute=780,location_id='loc_cafe',purpose='project',evidence=text),evidence=text)])
    result=finalize_character_offers(state,bundle,semantic,text,req(state,'역할은 정했어요.'),anchor_day=0)
    assert result.final_story.discussion.appointments[0].anchor_day==0
    assert result.final_story.discussion.appointments[0].day==1


@pytest.mark.parametrize('text', ['도서관으로 가는 길이 궁금해요.','지금 도서관 위치를 알려 주세요.','도서관으로 이동하는 방법이 뭐예요?'])
def test_place_information_is_not_an_invitation(text):
    state,bundle=fixture_state(2);state.scene.location_id='loc_classroom'
    p=suggested('도서관은 자료를 찾아볼 수 있는 곳이에요.',movement=dict(intent='INVITE',location_id='loc_library',evidence=text))
    after,_=FinalDirector().apply(state,req(state,text),bundle,p)
    assert not after.pending_actions and after.scene.location_id=='loc_classroom'


def test_model_guessed_reference_kind_cannot_resolve_ambiguous_acceptance():
    state,bundle=fixture_state(1);speech='저는 발표를 맡을게요. 동네 간판을 주제로 할까요?'
    register_offers(state,bundle,sem(offers=[dict(kind='roles',roles=[dict(actor='character',task='presentation',evidence='저는 발표를 맡을게요.')],evidence='저는 발표를 맡을게요.'),dict(kind='topic',topic='동네 간판',evidence='동네 간판을 주제로 할까요?')]),speech,'source')
    history=[StoredMessage(message_id=1,turn_id='source',speaker='CHARACTER',character_id='character_01',content=speech,created_at='test')]
    changes,notes=apply_player(state,bundle,sem(reference=dict(kind='topic',intent='ACCEPT',evidence='좋아요')),'좋아요','accept','ACCEPT',history)
    assert 'ambiguous_offer' in notes and not changes


def test_confirmed_topic_can_be_explicitly_withdrawn_by_reference():
    state,bundle=fixture_state(1);speech='동네 간판을 주제로 할까요?'
    register_offers(state,bundle,sem(offers=[dict(kind='topic',topic='동네 간판',evidence=speech)]),speech,'source')
    history=[StoredMessage(message_id=1,turn_id='source',speaker='CHARACTER',character_id='character_01',content=speech,created_at='test')]
    apply_player(state,bundle,sem(reference=dict(kind='topic',intent='ACCEPT',evidence='좋아요')),'좋아요','accept','ACCEPT',history)
    assert state.final_story.project.confirmed.topic
    text='아까 정한 주제 합의는 취소할게요.'
    apply_player(state,bundle,sem(reference=dict(kind='topic',intent='CANCEL',evidence=text)),text,'cancel','ACCEPT',[])
    assert state.final_story.project.confirmed.topic is None


def test_provider_usage_debug_links_call_order_without_key_or_raw_session(tmp_path,monkeypatch):
    import httpx
    from app.services.openai_provider import OpenAIProvider
    from app.services.final_debug import scope,generate
    from app.schemas.final_state import FinalProposal
    from test_openai_provider import completed
    state,bundle=fixture_state();key='offline-test-header-only'
    secret='sk-proj-123456789012345678901234'
    monkeypatch.setenv('DUOLINK_FINAL_DEBUG','1');monkeypatch.setenv('DUOLINK_VALIDATION_RUNTIME',str(tmp_path))
    p=OpenAIProvider(api_key=key,transport=httpx.MockTransport(lambda _:httpx.Response(200,json=completed(proposal(reply='검사 '+secret).model_dump()))))
    messages=build_messages(state,bundle,'안녕하세요',[],[],16384,semantic=True)
    with scope(state,req(state,'안녕하세요'),p):generate(p,messages,FinalProposal,'initial')
    text=(tmp_path/'turn-debug.jsonl').read_text(encoding='utf-8')
    rows=[json.loads(line) for line in text.splitlines()]
    usage=next(r for r in rows if r['kind']=='provider_usage')
    assert usage['call_index']==1 and usage['input_tokens']==100 and usage['cached_tokens']==50
    assert key not in text and secret not in text and state.session_id not in text and '[REDACTED]' in text


def test_full_schema_budget_trims_only_optional_history_before_transport():
    import httpx
    from app.services.openai_provider import OpenAIProvider
    from test_openai_provider import completed
    state,bundle=fixture_state(2)
    messages=build_messages(state,bundle,'지금 수업은 어떤가요?',[],[],16384,semantic=True)
    data=json.loads(messages[1]['content']);data['history']=[dict(speaker='PLAYER',text='긴 대화 '*300) for _ in range(24)]
    messages[1]['content']=json.dumps(data,ensure_ascii=False)
    original=messages[1]['content'];seen=[]
    def transport(request):
        payload=json.loads(request.content);actual=json.loads(payload['input'][1]['content']);seen.append(actual)
        assert actual['discussion_state']==data['discussion_state'] and actual['latest_player_message']==data['latest_player_message']
        assert len(actual['history'])<24 and actual['action_options']==data['action_options']
        return httpx.Response(200,json=completed(proposal().model_dump()))
    p=OpenAIProvider(api_key='offline-budget',transport=httpx.MockTransport(transport))
    p.generate(messages,constrained_proposal(messages))
    assert len(seen)==1 and messages[1]['content']==original


def test_required_context_overflow_never_reaches_transport():
    import httpx
    from app.services.openai_provider import OpenAIProvider
    from app.services.ollama_provider import StoryAIContextTooLarge
    def forbidden(_):raise AssertionError('must not send an oversized prompt')
    p=OpenAIProvider(api_key='offline-budget',transport=httpx.MockTransport(forbidden))
    with pytest.raises(StoryAIContextTooLarge):p.generate([dict(role='user',content='필수 문맥 '*20000)])


def test_confirmed_appointment_reply_uses_calendar_facts():
    from app.services.final_turn import dialogue_valid
    state,bundle=fixture_state(2);text='내일 오후 1시에 카페에서 과제 회의를 합시다.'
    update_appointment(state,bundle,MeetingTerm(relative_day=1,minute=780,location_id='loc_cafe',purpose='project',evidence=text),text,'schedule',accepted=True)
    diagnostic=dict(action='NONE',approved=True)
    assert dialogue_valid('내일 오후 1시에 카페에서 만나기로 했죠.',state,diagnostic,'',[])
    assert not dialogue_valid('내일 오후 2시에 카페에서 만나기로 했죠.',state,diagnostic,'',[])
