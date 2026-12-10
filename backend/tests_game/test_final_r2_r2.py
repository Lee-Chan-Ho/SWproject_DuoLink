"""CPU semantic suggestions test state authority, not live GPT interpretation."""
import json
import pytest
from app.schemas.final_discussion import DiscussionProposal,PersonalFact,MeetingTerm,RoleTerm
from app.services.final_discussion import bound,update_appointment,apply_player,register_offers
from app.services.final_evidence import grounded_clause
from app.services.final_personal import valid_fact,apply_facts,social_grounded
from app.services.final_memory import story_recall,declarations
from app.services.final_director import FinalDirector
from app.services.final_turn import FinalTurnProcessor
from app.services.final_resolver import resolve_final
from app.schemas.game import StoredMessage
from final_story_support import fixture_state,proposal,event_proposal
from test_final_discussion import Play,roles_ready,sem,suggested,req,Queue


def person(category,value,text,attitude='LIKE',actor='player'):
    return dict(category=category,value=value,evidence=text,attitude=attitude,actor=actor)


@pytest.mark.parametrize('question',['회의는 언제 괜찮으세요?','수업 뒤에는 뭐 하세요?','다른 자료도 필요할까요?'])
def test_independent_commitment_not_absorbed_by_later_question(question):
    text='저는 발표를 맡을게요. '+question
    assert bound(text,'저는 발표를 맡을게요.',character=True)


@pytest.mark.parametrize('text',[
    '저는 발표를 맡지 않아요. 언제 괜찮으세요?',
    '만약 역할을 정한다면. 저는 발표를 맡을게요.',
    '친구가 저는 발표를 맡을게요 라고 말했어요.',
    '"저는 발표를 맡을게요."라는 예문이에요.',
])
def test_substring_selection_cannot_strip_safety_context(text):
    assert not grounded_clause(text,'발표',question=False)


@pytest.mark.parametrize('text',[
    '다음 회의는 언제쯤이 좋을까요?','내일 어디서 만나는 게 좋을까요?',
    '회의 장소를 바꾸면 어떨까요?','우리 약속을 다시 정할까요?',
])
def test_prospective_questions_reach_model_not_direct_recall(text):
    s,b=fixture_state(2);s.final_story.discussion.role_commitments['player']='old'
    assert story_recall(s,text,[],b) is None


@pytest.mark.parametrize('text',['우리가 아까 몇 시에 만나기로 했죠?','지난번 회의 장소가 어디였죠?'])
def test_retrospective_appointment_reads_only_confirmed_record(text):
    s,b=fixture_state(2);t='내일 오후 2시에 도서관에서 과제 회의를 해요.'
    update_appointment(s,b,MeetingTerm(relative_day=1,minute=840,location_id='loc_library',purpose='project',evidence=t),t,'schedule',accepted=True)
    assert '14:00' in story_recall(s,text,[],b)


def test_incremental_meeting_and_unrelated_role_noop_via_api(tmp_path):
    f=Play(tmp_path/'flow')
    try:
        roles_ready(f);roles_source=f.state().final_story.project.confirmed.roles_source
        text='저는 자료를 조사할게요.'
        f.turn(text,suggested('편하게 준비해요.',roles=[dict(actor='player',task='research',mode='DECLARE',evidence=text)]))
        assert not f.state().final_story.project.proposed_roles
        reply='내일 오후에 과제 회의를 할까요?'
        f.turn('다음 회의는 언제가 좋을까요?',suggested(reply,offers=[dict(kind='meeting',meeting=dict(relative_day=1,time_band='afternoon',purpose='project',evidence=reply),evidence=reply)]))
        a=f.state().final_story.discussion.appointments[-1];anchor=a.day
        old=f.state().final_story.discussion.offers[-1]
        text='좋아요. 구체적인 장소와 시간은요?';reply='내일 오후 2시에 도서관에서 만나면 어떨까요?'
        p=suggested(reply,reference=dict(offer_id=old.offer_id,kind='meeting',intent='ACCEPT',evidence='좋아요.'),offers=[dict(kind='meeting',meeting=dict(appointment_id=a.appointment_id,mode='AMEND',relative_day=1,minute=840,location_id='loc_library',purpose='project',evidence=reply),evidence=reply)])
        p.character_reaction='NONE';f.turn(text,p)
        a=f.state().final_story.discussion.appointments[-1]
        assert a.minute==840 and a.day==anchor and a.location_id=='loc_library' and a.status=='PROPOSED'
        current=f.state().final_story.discussion.offers[-1]
        p=suggested('내일 오후 2시에 도서관에서 만나요.',reference=dict(offer_id=current.offer_id,kind='meeting',intent='ACCEPT',evidence='그렇게 해요.'))
        p.character_reaction='NONE';result=f.turn('그렇게 해요.',p)
        assert '자료 조사' not in result['messages'][-1]['content']
        assert f.state().final_story.discussion.appointments[-1].status=='CONFIRMED'
        assert f.state().final_story.project.confirmed.roles_source==roles_source
        f.restart()
        text='그럼 약속한 시간에 봐요.'
        transition=f.turn(text,suggested('내일 오후에 봬요.',scene=dict(intent='NEXT_MEETING',evidence=text)))
        assert f.state().final_story.day==anchor and f.state().scene.location_id=='loc_classroom'
        assert f.state().final_story.discussion.scene_phase=='TRAVEL'
        assert '지금 강의실' in transition['messages'][-1]['content'] and '내일 오후' not in transition['messages'][-1]['content']
    finally:f.close()


@pytest.mark.parametrize('text',['내일 봬요.','내일 뵐게요.','오늘은 여기까지 하고 다음에 만나요.','그럼 약속한 시간에 봐요.'])
def test_valid_meeting_close_never_teleports(text):
    s,b=fixture_state(2);s.scene.location_id='loc_classroom'
    t='내일 오후 2시에 도서관에서 과제 회의를 해요.'
    a,_=update_appointment(s,b,MeetingTerm(relative_day=1,minute=840,location_id='loc_library',purpose='project',evidence=t),t,'schedule',accepted=True)
    after,_=FinalDirector().apply(s,req(s,text),b,suggested(scene=dict(intent='NEXT_MEETING',evidence=text)))
    assert after.final_story.day==a.day and after.scene.location_id=='loc_classroom'
    assert after.story==s.story and after.final_story.reward_ledger==s.final_story.reward_ledger


@pytest.mark.parametrize('text,value,category,attitude',[
 ('전 재즈 주로 들어요.','재즈','music_genre','LIKE'),
 ('EDM 사운드가 좋죠.','EDM','music_genre','LIKE'),
 ('발라드도 좋아하는 편이에요.','발라드','music_genre','LIKE'),
 ('밴드 오로라 노래 많이 듣죠.','오로라','music_artist','LIKE'),
 ('요즘 오로라의 별빛을 자주 들어요.','오로라','music_artist','LIKE'),
 ('발라드는 새벽밴드 노래 많이 듣죠.','새벽밴드','music_artist','LIKE'),
 ('별빛이라는 곡을 좋아해요.','별빛','music_song','LIKE'),
 ('저도 등산 좋아해요.','등산','hobby','LIKE'),
 ('요즘은 예전만큼 재즈를 듣지 않아요.','재즈','music_genre','LESS'),
 ('저는 클래식 음악을 좋아하지 않아요.','클래식','music_genre','DISLIKE'),
])
def test_typed_personal_fact_independently_validates_attitude(text,value,category,attitude):
    assert valid_fact(text,PersonalFact(**person(category,value,text,attitude)))
    wrong='DISLIKE' if attitude=='LIKE' else 'LIKE'
    assert not valid_fact(text,PersonalFact(**person(category,value,text,wrong)))


@pytest.mark.parametrize('text,value',[
 ('친구가 재즈를 좋아한다고 했어요.','재즈'),('서윤씨는 재즈를 좋아해요.','재즈'),
 ('만약 제가 재즈를 좋아한다면?','재즈'),('재즈 좋아하세요?','재즈'),
 ('민수는 재즈를 좋아해요.','재즈'),('저도 산책 좋아해요.','책'),
 ('저는 재즈를 좋아하지 않아요.','재즈'),
])
def test_personal_fact_rejects_wrong_subject_question_negation_or_partial_word(text,value):
    assert not valid_fact(text,PersonalFact(**person('music_genre',value,text)))


@pytest.mark.parametrize('text',['아마 저는 재즈를 좋아할지도 몰라요.','재즈를 좋아할 것 같아요.','저는 재즈를 듣고 싶어요.'])
def test_uncertain_or_desired_preference_is_not_a_confirmed_fact(text):
    assert not valid_fact(text,PersonalFact(**person('music_genre','재즈',text)))


@pytest.mark.parametrize('text',['서윤씨 음악 취향 기억해요?','친구가 좋아하던 음악 기억해요?'])
def test_other_speaker_recall_cannot_return_player_preference(text):
    from app.services.final_personal import preference_recall
    s,b=fixture_state(2);t='전 재즈 주로 들어요.'
    apply_facts(s,req(s,t),sem(personal_facts=[person('music_genre','재즈',t)]))
    assert preference_recall(s,text) is None


@pytest.mark.parametrize('text',['제 취향 기억해요?','제가 뭘 좋아한다고 했는지 기억해요?'])
def test_generic_recall_uses_current_polarity_not_an_older_like(text):
    from app.services.final_personal import preference_recall
    s,b=fixture_state(2);old='전 재즈 주로 들어요.';new='저는 재즈를 좋아하지 않아요.'
    apply_facts(s,req(s,old,'old'),sem(personal_facts=[person('music_genre','재즈',old)]))
    apply_facts(s,req(s,new,'new'),sem(personal_facts=[person('music_genre','재즈',new,'DISLIKE')]))
    assert '좋아하지 않는다고' in preference_recall(s,text)


def test_memory_no_score_latest_correction_restart_and_isolation(tmp_path):
    f=Play(tmp_path/'f');other=Play(tmp_path/'o')
    try:
        roles_ready(f);before=f.state().relationships['character_01'].model_dump()
        text='전 재즈 주로 들어요.'
        f.turn(text,suggested('재즈를 즐겨 들으시는군요.',personal_facts=[person('music_genre','재즈',text)]))
        source=f.state().final_story.discussion.preferences['music_genre:재즈'].source_request_id
        f.turn(text,suggested('음악 이야기 좋아요.',personal_facts=[person('music_genre','재즈',text)]))
        assert f.state().final_story.discussion.preferences['music_genre:재즈'].source_request_id==source
        text='요즘은 예전만큼 재즈를 듣지 않아요.'
        f.turn(text,suggested('지금의 취향을 기억할게요.',personal_facts=[person('music_genre','재즈',text,'LESS')]))
        assert len(f.state().final_story.discussion.preferences)==1
        assert f.state().relationships['character_01'].model_dump()==before
        f.restart();calls=len(f.provider.calls)
        result=f.turn('제가 좋아하던 음악 장르 기억해요?')
        assert '덜 즐긴다고' in result['messages'][-1]['content'] and len(f.provider.calls)==calls
        assert not other.state().final_story.discussion.preferences
    finally:f.close();other.close()


@pytest.mark.parametrize('text',['안녕하세요~ 전 하람이라고 해요 같이 앉아요','안녕하세요. 전 하람이라고 해요. 같이 앉아요.'])
def test_compound_introduction_discloses_actual_name(text):
    assert declarations(text)['name']=='하람'


def test_semantic_social_requires_real_shared_interest_not_disclosure_or_partial_word():
    s,b=fixture_state(2);speech='저는 산책을 좋아해요.'
    history=[StoredMessage(message_id=1,turn_id='c',speaker='CHARACTER',character_id='character_01',content=speech,created_at='test')]
    text='저도 산책 좋아해요.';meaning=dict(kind='share_interest',evidence=text,topic='산책',character_evidence=speech)
    p=proposal('SOCIAL','character_01',social='share_interest').model_copy(update={'discussion':sem(social=meaning)})
    assert resolve_final(s,b,text,p,history)['type']=='SOCIAL'
    assert resolve_final(s,b,text,proposal('SOCIAL','character_01',social='share_interest'),history)['type']=='NONE'
    meaning['topic']='책';p.discussion=sem(social=meaning)
    assert resolve_final(s,b,text,p,history)['type']=='NONE'
    meaning['topic']='산책';meaning['character_evidence']='저도 모르는 창작 정보';p.discussion=sem(social=meaning)
    assert resolve_final(s,b,text,p,history)['type']=='NONE'


def test_cpu_natural_project_route_through_chapter_three(tmp_path):
    f=Play(tmp_path/'route')
    try:
        roles_ready(f)
        assert f.state().final_story.chapter==2
        text='같이 도서관에서 준비할까요?'
        f.turn(text,suggested('같이 도서관에 가요.',movement=dict(intent='INVITE',location_id='loc_library',evidence=text)))
        text='그럼 지금 출발해요.';f.turn(text,suggested('도서관에 도착했어요.',movement=dict(intent='DEPART',location_id='loc_library',evidence=text)))
        text='자료를 이 방향으로 정리했어요. 더 할 게 없다면 쉬어도 될까요?'
        p=proposal('EVENT','event_03_first_project','cooperative',reply='과제 방향을 함께 정했네요.').model_copy(update={'discussion':sem(action_evidence='자료를 이 방향으로 정리했어요.')})
        f.turn(text,p);assert f.state().story.active_event_id=='event_04_project_crisis'
        text='자료를 함께 수정해서 문제를 해결하자.'
        f.turn(text,proposal('SOCIAL','character_01',social='solve_problem_together',reply='함께 살펴봐요.'))
        f.turn('함께 수정한 자료로 발표를 준비하자.',proposal('EVENT','event_04_project_crisis','supported',reply='수정한 자료를 준비했어요.'))
        assert f.state().story.active_event_id=='event_05_presentation'
        text='같이 강의실로 가요.';f.turn(text,suggested('강의실에 같이 가요.',movement=dict(intent='INVITE',location_id='loc_classroom',evidence=text)))
        text='그럼 지금 출발해요.';f.turn(text,suggested('강의실에 도착했어요.',movement=dict(intent='DEPART',location_id='loc_classroom',evidence=text)))
        from final_story_support import presentation_participation
        text,p=presentation_participation();f.turn(text,p)
        f.turn('발표를 마쳤어 함께 고생했어.',proposal('EVENT','event_05_presentation','successful',reply='준비한 발표를 마쳤어요.'))
        assert f.state().final_story.chapter==3 and f.state().story.active_event_id=='event_06_personal_meeting'
        f.restart()
    finally:f.close()


@pytest.mark.parametrize('index',range(18))
def test_common_evidence_span_keeps_all_main_event_location_guards(index):
    s,b=fixture_state(index);eid=s.story.active_event_id;text,p=event_proposal(b,eid)
    p.discussion=sem(action_evidence=text)
    allowed=next(e.allowed_locations for e in b.events if e.event_id==eid)
    wrong=s.model_copy(deep=True);wrong.scene.location_id=next(p.location_id for p in b.locations if p.location_id not in allowed)
    after,_=FinalDirector().apply(wrong,req(wrong,text),b,p)
    assert after.story.event_status[eid]!='COMPLETED' or index==7 and p.action.type=='CONFESS' and after.story.event_results.get(eid)!='accepted'


@pytest.mark.parametrize('eid',[f'sub_{n:02}_'+suffix for n,suffix in enumerate(['cafe','rain','dinner','photo','exam','festival','movie','birthday','past_love','night_chat','work','gift'],1)])
def test_sub_event_semantics_never_bypass_allowed_place(eid):
    s,b=fixture_state(sub=eid);text,p=event_proposal(b,eid);p.discussion=sem(action_evidence=text)
    allowed=next(e.allowed_locations for e in b.events if e.event_id==eid)
    s.scene.location_id=next(p.location_id for p in b.locations if p.location_id not in allowed)
    after,_=FinalDirector().apply(s,req(s,text),b,p)
    assert after.story.event_status[eid]!='COMPLETED'


def test_post_offer_transition_guidance_and_diagnostics(tmp_path,monkeypatch):
    root=tmp_path/'flow';root.mkdir();monkeypatch.setenv('DUOLINK_FINAL_DEBUG','1');monkeypatch.setenv('DUOLINK_VALIDATION_RUNTIME',str(root))
    f=Play(root)
    try:
        f.turn('안녕하세요.',proposal(reply='만나서 반가워요.'))
        text='전 자료 조사를 하고 싶어요.';reply='좋아요. 저는 발표를 맡을게요. 회의는 언제 괜찮으세요?'
        result=f.turn(text,suggested(reply,roles=[dict(actor='player',task='research',mode='DECLARE',evidence=text)],offers=[dict(kind='roles',commit=True,roles=[dict(actor='character',task='presentation',mode='DECLARE',evidence='저는 발표를 맡을게요.')],evidence='저는 발표를 맡을게요.')]))
        assert f.state().final_story.chapter==2
        assert '도서관' in result['messages'][-1]['content']
        logs=[json.loads(x) for x in (root/'turn-debug.jsonl').read_text(encoding='utf-8').splitlines()]
        post=[x for x in logs if x['kind']=='post_director'][-1]
        assert post['chapter_before']==1 and post['chapter_after']==2 and post['completed_now']==['event_02_team_agreement']
        assert any(x['kind']=='offer_decision' and x['approved'] for x in logs)
    finally:f.close()


@pytest.mark.parametrize('text',['내일 안 봐요.','약속을 취소하고 다음에 안 만나요.','내일 만나지 않을래요.'])
def test_close_refusal_does_not_advance_calendar(text):
    s,b=fixture_state(2);t='내일 오후 2시에 도서관에서 과제 회의를 해요.'
    update_appointment(s,b,MeetingTerm(relative_day=1,minute=840,location_id='loc_library',purpose='project',evidence=t),t,'schedule',accepted=True)
    after,_=FinalDirector().apply(s,req(s,text),b,suggested(scene=dict(intent='NEXT_MEETING',evidence=text)))
    assert after.final_story.day==s.final_story.day


@pytest.mark.parametrize('kind,text',[
 ('compliment','서윤씨는 설명을 정말 친절하게 해요.'),
 ('listen_to_concern','서윤씨 마음이 힘들었겠어요. 이야기를 들어줄게요.'),
 ('respect_opinion','서윤씨 의견을 존중하고 싶어요.'),
 ('mild_rudeness','너는 정말 귀찮아.'),('insult','너는 멍청해.'),
 ('selfish_behavior','너는 내 일정만 따라야 해요.'),
])
def test_semantic_social_existing_kinds_remain_bounded_by_director(kind,text):
    s,b=fixture_state(2);s.relationships['character_01'].affection=50;s.relationships['character_01'].trust=50
    p=proposal('SOCIAL','character_01',social=kind).model_copy(update={'discussion':sem(social=dict(kind=kind,evidence=text))})
    after,_=FinalDirector().apply(s,req(s,text),b,p)
    reward=b.final_policy.social[kind].reward
    assert after.relationships['character_01'].affection==50+reward.affection
    assert after.relationships['character_01'].trust==50+reward.trust
    assert after.story.ending_id is None


def test_semantic_shared_interest_keeps_window_quota_and_text_limit():
    s,b=fixture_state(2);s.relationships['character_01'].affection=50;s.relationships['character_01'].trust=50
    speech='저는 등산을 좋아해요.';h=[StoredMessage(message_id=1,turn_id='speaker',speaker='CHARACTER',character_id='character_01',content=speech,created_at='test')]
    def sharing(text):return proposal('SOCIAL','character_01',social='share_interest').model_copy(update={'discussion':sem(social=dict(kind='share_interest',topic='등산',character_evidence=speech,evidence=text))})
    s,_=FinalDirector().apply(s,req(s,'저도 등산을 좋아해요.','first'),b,sharing('저도 등산을 좋아해요.'),h)
    assert s.relationships['character_01'].affection==52
    s,_=FinalDirector().apply(s,req(s,'나도 등산을 즐겨요.','soon'),b,sharing('나도 등산을 즐겨요.'),h)
    assert s.relationships['character_01'].affection==52
    for n in range(7):s,_=FinalDirector().apply(s,req(s,'다른 일상 이야기도 나눠요.',str(n)),b,proposal())
    s,_=FinalDirector().apply(s,req(s,'우리 공통 취미인 등산이 좋아요.','second'),b,sharing('우리 공통 취미인 등산이 좋아요.'),h)
    assert s.relationships['character_01'].affection==54
    for n in range(7):s,_=FinalDirector().apply(s,req(s,'다른 일상 이야기도 나눠요.','more'+str(n)),b,proposal())
    s,_=FinalDirector().apply(s,req(s,'저도 등산을 정말 좋아해요.','quota'),b,sharing('저도 등산을 정말 좋아해요.'),h)
    assert s.relationships['character_01'].affection==54 and s.final_story.social_counts['2:share_interest']==2
