"""Bounded, current-scene opportunities; the existing Director owns all effects.

Records reference approved actions and delivered NPC work. They neither replace
the project/appointment ledgers nor award points, move locations or choose endings.
"""
import re
from contextvars import ContextVar
from app.schemas.final_state import SceneProgress
from app.services.final_language import safe_evidence
from app.services.final_evidence import grounded_clause
_selected=ContextVar('selected_final_activity',default=None)

SCENES={
 'event_03_first_project':('모은 사례와 준비 방향을 함께 살펴보고 이번 준비를 마무리할 수 있다.','자료를 비교하고 방향을 정하는 공동 작업'),
 'event_04_project_crisis':('발표 자료의 디자인이 내용과 잘 맞지 않는 문제가 생겼다. 함께 고치고 확인할 수 있다.','디자인 문제를 구체적으로 살펴보고 공동으로 수정한 뒤 검토'),
 'event_05_presentation':('발표 준비가 끝나 다음 수업의 발표 장면에 참여할 기회다. 준비와 실제 발표는 별개다.','강의실에서 실제 자료 설명·발표 참여 후 결과 확인'),
 'event_06_personal_meeting':('팀 프로젝트 이후다. 개인적인 만남을 가질지, 일상을 나눌지 자유롭게 정할 수 있다.','개인적인 만남을 제안하거나 보류'),
 'event_09_job_offer':('서윤이 지원한 디자인 회사에서 합격 소식을 전할 상황이다.','캐릭터가 합격 소식을 전하고 플레이어가 반응'),
 'event_12_graduation':('마지막 학기의 졸업식 장면에 함께 참여할 기회다.','캠퍼스의 졸업식 참여와 서로의 수고를 돌아보기'),
 'event_16_anniversary':('두 사람의 기념일을 어떻게 함께 보낼지 이야기할 기회다.','기념일과 함께한 경험을 돌아보기'),
}


def sync(state,request,bundle,prior=None):
    f=state.final_story
    for eid,record in f.progression.items():
        if state.story.event_status.get(eid)=='COMPLETED':record.phase='COMPLETED';record.awaiting=None
    eid=state.story.active_event_id
    if eid in SCENES and eid not in f.progression:
        f.progression[eid]=SceneProgress(introduced_source=request.request_id)
    record=f.progression.get(eid)
    if record:
        pause=bool(re.search(r'잠깐\s*쉬|나중|지금은\s*그만|다른\s*이야기|일상\s*이야기',request.message))
        proceed=bool((prior is None or prior.story.active_event_id==eid) and safe_evidence(request.message) and re.search(r'마무리|진행|완성|해결|다음.{0,12}(?:뭘|뭐|어떻게|할까)|준비.{0,8}끝',request.message))
        record.intent='PAUSE' if pause else 'PROCEED' if proceed else 'FREE_CHAT'
        if pause:record.deferred=True
        elif proceed:
            record.deferred=False
            if record.last_observed_source!=request.request_id:record.progress_requests+=1
            places=next(e.allowed_locations for e in bundle.events if e.event_id==eid)
            record.blocked_reason='wrong_location' if state.scene.location_id not in places else 'joint_work_needed' if eid=='event_04_project_crisis' and not f.facts.get('project_solution') else 'participation_needed' if eid=='event_05_presentation' and record.phase!='PERFORMING' else 'await_current_result'
        record.last_observed_source=request.request_id
    # Close an actually attended meeting on departure, a finished scene or a
    # later day. A never-attended past appointment must not be marked fulfilled.
    d=f.discussion;a=next((a for a in d.appointments if a.appointment_id==d.active_appointment_id),None)
    attended=prior is not None and prior.final_story.discussion.scene_phase=='AT_MEETING' and prior.final_story.discussion.active_appointment_id==d.active_appointment_id
    if a and attended and d.scene_phase=='AT_MEETING' and a.status=='CONFIRMED' and (f.day>a.day or state.scene.location_id!=a.location_id or re.search(r'오늘은?\s*여기까지|대화.{0,8}(?:마치|마무리)|이제\s*(?:헤어|쉴)',request.message)):
        a.status='COMPLETED';d.scene_phase='CONVERSATION';d.active_appointment_id=None
        for offer in d.offers:
            if offer.appointment_id==a.appointment_id and offer.status=='PROPOSED':offer.status='ACCEPTED'


def context(state,bundle):
    eid=state.story.active_event_id;record=state.final_story.progression.get(eid)
    if eid not in SCENES:return None
    places=next(e.allowed_locations for e in bundle.events if e.event_id==eid)
    activity=SCENES[eid][1]
    if eid=='event_04_project_crisis' and state.final_story.facts.get('project_solution'):activity='공동 수정 기록이 있으므로 수정안을 확인하고 발표 준비를 마무리할 기회'
    if eid=='event_05_presentation' and record and record.phase=='PERFORMING':activity='진행 중인 발표에서 설명·질의응답을 이어가고 결과를 함께 확인'
    allowed=[]
    if state.scene.location_id in places and not state.final_story.remote:
        allowed=['DEFER']
        if eid=='event_04_project_crisis':allowed+=['REVIEW'] if state.final_story.facts.get('project_solution') else ['OFFER_WORK','WORK']
        elif eid=='event_05_presentation':allowed+=['REVIEW'] if record and record.phase=='PERFORMING' else ['PARTICIPATE']
        elif eid=='event_09_job_offer':allowed+=['ACKNOWLEDGE']
        elif eid=='event_12_graduation':allowed+=['PARTICIPATE']
    return dict(situation=SCENES[eid][0],activity=activity,allowed_activities=allowed,phase=record.phase if record else 'INTRODUCED',
        awaiting=record.awaiting if record else None,deferred=record.deferred if record else False,
        at_scene=state.scene.location_id in places,work=[x for x in (record.work_evidence if record else [])][-2:],
        prior_work=[x for x in (state.final_story.progression.get('event_03_first_project').work_evidence if eid=='event_04_project_crisis' and state.final_story.progression.get('event_03_first_project') else [])][-2:],
        actionable_stall=bool(record and record.intent=='PROCEED' and record.progress_requests>=2 and not record.deferred),
        blocked_reason=record.blocked_reason if record and record.intent=='PROCEED' else None,
        instruction='현재 장면의 기회이며 이동·동의·관계·결과는 Director가 검증한다.')


def bounded(text,quote):
    from app.services.final_activity_evidence import source_span
    return bool(source_span(text,quote))


def delivered_evidence(reply,quote):
    if quote not in reply:return None
    if bounded(reply,quote):return quote
    from app.services.final_evidence import clauses
    return next((part for part in clauses(quote) if bounded(reply,part) and re.search(r'자료|발표|수정|디자인|검토|졸업|합격',part)),None)


def verified_work(state,text,semantic):
    marker=_selected.get()
    term=semantic.activity if semantic else None
    return bool(marker and term and term.kind=='WORK' and
        marker[:4]==(state.session_id,state.state_version,term.event_id,term.evidence) and
        term.event_id=='event_04_project_crisis' and term.evidence in text)


def work_acceptance(state,text,history):
    marker=_selected.get();record=state.final_story.progression.get(state.story.active_event_id)
    recent=history[-1] if history else None
    return bool(marker and marker[:2]==(state.session_id,state.state_version) and record and record.awaiting=='WORK'
        and re.fullmatch(r'(?:네[,\s]*)?(?:좋아요|알겠어요|그렇게\s*해요|좋죠)[.!]*',text.strip())
        and recent and recent.speaker=='CHARACTER' and recent.turn_id==record.last_source
        and re.search(r'함께|같이',recent.content) and re.search(r'수정|고쳐|보완',recent.content)
        and grounded_clause(recent.content,recent.content,question=True))


def grounded_activity(state,bundle,text,proposal):
    term=proposal.discussion.activity if proposal.discussion else None
    if not term or term.event_id!=state.story.active_event_id or term.event_id not in SCENES:return None
    if term.actor not in {None,'player','shared'} or term.mode in {'FUTURE','HYPOTHETICAL','DENIED'}:return None
    if not bounded(text,term.evidence):return None
    if not bounded(proposal.reply,term.character_evidence):return None
    event=next(e for e in bundle.events if e.event_id==term.event_id)
    if state.scene.location_id not in event.allowed_locations or state.final_story.remote:return None
    if term.kind!='DEFER' and proposal.character_reaction!='ACCEPT':
        from app.services.final_activity_evidence import completed_review
        if proposal.character_reaction!='NONE' or not completed_review(state,text,term,proposal.reply):return None
    return term


def result_evidence(state,bundle,text,proposal):
    """Existing EVENT outcome backed by a performed scene, never a fabricated quote."""
    term=grounded_activity(state,bundle,text,proposal)
    if not term:return False
    if _selected.get()!=(state.session_id,state.state_version,term.event_id,term.evidence,proposal.reply):return False
    eid=term.event_id;record=state.final_story.progression.get(eid);f=state.final_story
    positive=bundle.final_policy.events[eid].positive
    if eid=='event_04_project_crisis':
        from app.services.final_activity_evidence import completed_review
        if completed_review(state,text,term,proposal.reply) and proposal.event_outcome==positive:return True
        if re.fullmatch(r'(?:네[,\s]*)?(?:좋아요|알겠어요|그렇게\s*해요)[.!]*',text.strip()):
            # The selected-reply caller proves the current review offer.
            if not record or record.awaiting!='REVIEW':return False
        return bool(term.kind=='REVIEW' and f.facts.get('project_solution') and
            re.search(r'확인|검토|이\s*(?:대로|안|내용)|마무리|준비|좋아요',term.evidence) and
            re.search(r'확인했|검토했|확인해\s*보니|검토해\s*보니|확인한|검토한|준비.{0,6}(?:됐|끝)|완성|문제.{0,8}해결|수정.{0,12}(?:됐|확인|자료로)',term.character_evidence) and proposal.event_outcome==positive)
    if eid=='event_05_presentation':
        if not(record and record.phase=='PERFORMING' and record.player_sources and term.kind=='REVIEW'):return False
        if not re.search(r'설명|질문|답|정리|발표|마무리|수고',term.evidence):return False
        if not re.search(r'발표.{0,16}(?:끝났|마쳤|마무리|끝냈)|설명.{0,10}마쳤',term.character_evidence):return False
        outcome=proposal.event_outcome
        if outcome=='successful':return bool(re.search(r'성공|잘.{0,10}전달',term.character_evidence))
        if outcome=='unsatisfactory':return bool(re.search(r'아쉬|미흡|실수',term.character_evidence))
        return outcome=='ordinary'
    if eid=='event_09_job_offer':
        return bool(term.kind=='ACKNOWLEDGE' and re.search(r'축하|기쁘|잘됐|응원',term.evidence) and re.search(r'합격|취업',term.character_evidence) and proposal.event_outcome==positive)
    if eid=='event_12_graduation':
        return bool(term.kind=='PARTICIPATE' and re.search(r'참석|함께.{0,8}(?:가요|할게)|축하',term.evidence) and re.search(r'졸업식.{0,10}참석|졸업.{0,10}축하',term.character_evidence) and proposal.event_outcome==positive)
    return False


def selected_activity(trial,origin,bundle,request,proposal,reply,history):
    """Try an alternative action from the same pre-turn state, at most once.

    Only a selected original NPC utterance can witness work. The resulting state
    still has exactly origin.version+1; no second turn, reward or DB write occurs.
    """
    term=proposal.discussion.activity if proposal.discussion else None
    if not term or term.event_id!=origin.story.active_event_id or trial.story.active_event_id!=origin.story.active_event_id:return trial
    if term.character_evidence not in reply:return trial
    if term.kind in {'WORK','OFFER_WORK'}:
        from app.services.final_activity_evidence import participation_span
        span=participation_span(request.message,term.evidence)
        if not span:return trial
        term=term.model_copy(update={'evidence':span})
        proposal=proposal.model_copy(update={'discussion':proposal.discussion.model_copy(update={'activity':term})})
    selected=proposal.model_copy(update={'reply':reply})
    from app.services.final_activity_evidence import short_acceptance
    prior_record=origin.final_story.progression.get(term.event_id)
    if term.kind=='OFFER_WORK' and prior_record and prior_record.awaiting=='WORK' and short_acceptance(request.message) and proposal.character_reaction=='ACCEPT':
        # Recover a model's repeated offer label only against the saved current
        # offer. All source/actor/place/consent checks below still run.
        term=term.model_copy(update={'kind':'WORK'})
        selected=selected.model_copy(update={'discussion':selected.discussion.model_copy(update={'activity':term})})
    if term.kind=='OFFER_WORK':
        record=trial.final_story.progression.get(term.event_id)
        from app.services.final_activity_evidence import source_span,TASK,npc_joint_voice
        if (record and not record.deferred and not origin.final_story.facts.get('project_solution') and term.event_id=='event_04_project_crisis' and origin.scene.location_id=='loc_library'
            and source_span(request.message,term.evidence)
            and term.actor in {None,'shared'} and term.mode not in {'FUTURE','HYPOTHETICAL','DENIED'}
            and source_span(reply,term.character_evidence)
            and npc_joint_voice(reply,term.character_evidence,term.evidence) and re.search(TASK,reply)
            and not origin.final_story.remote):
            record.awaiting='WORK';record.last_source=request.request_id;record.last_action='OFFER_WORK'
            record.character_sources=(record.character_sources+[request.request_id])[-16:]
        return trial
    if term.kind=='DEFER':
        if safe_evidence(request.message) and re.search(r'나중|잠깐\s*쉬|지금은|미루|일상|다른\s*이야기|싫|하지\s*않|안\s*할',request.message):
            record=trial.final_story.progression.get(term.event_id)
            if record:record.deferred=True;record.awaiting=None;record.last_source=request.request_id
        return trial
    if not grounded_activity(origin,bundle,request.message,selected):return trial
    # Never replace another approved action or a binding negotiation.
    rejected_current_review=bool(term.kind=='REVIEW' and proposal.action.type=='EVENT'
        and proposal.action.target_id==term.event_id
        and trial.story==origin.story and trial.relationships==origin.relationships
        and trial.scene.location_id==origin.scene.location_id and trial.pending_actions==origin.pending_actions)
    if (proposal.action.type!='NONE' and not rejected_current_review) or trial.final_story.project!=origin.final_story.project:return trial
    sem=selected.discussion
    if sem.offers or sem.meeting or sem.reference or sem.movement or sem.scene or sem.roles or sem.topic:return trial
    eid=term.event_id;record=trial.final_story.progression.get(eid)
    if not record:return trial
    if term.kind=='REVIEW' and re.fullmatch(r'(?:네[,\s]*)?(?:좋아요|알겠어요|그렇게\s*해요)[.!]*',request.message.strip()):
        recent=history[-1] if history else None
        if record.awaiting!='REVIEW' or not recent or recent.speaker!='CHARACTER' or recent.turn_id!=record.last_source:return trial
    if eid=='event_05_presentation' and term.kind=='PARTICIPATE':
        if record.phase not in {'INTRODUCED','WORKING'}:return trial
        from app.services.final_activity_evidence import current_joint_work
        # Participation is a present, source-bound cooperative activity, not a
        # second conjugation classifier. Starting a presentation and explaining
        # its material can be expressed in separate clauses by either speaker.
        # This records performance only; the result still needs a later review.
        if not re.search(r'발표|질문|자료|설명',term.evidence):return trial
        if not re.search(r'발표|자료|설명',term.character_evidence):return trial
        cooperative=current_joint_work(origin,request.message,term,reply,history)
        # Preserve the existing independently stated contributions: the player
        # starts their part while the NPC explicitly describes performing theirs.
        # Both spans have already passed source/modality/actor/place checks.
        individual_parts=bool(re.search(r'제가|저는|내가|나는',term.evidence)
            and re.search(r'자료.{0,16}(?:설명|전달|보여|발표)|발표.{0,10}(?:시작|할게|진행)|질문.{0,12}답',term.evidence)
            and re.search(r'발표.{0,10}(?:시작|진행)|자료.{0,12}설명',term.character_evidence)
            and not re.search(r'[?？]|싶|할까요|했으면',term.evidence+term.character_evidence))
        if not (cooperative or individual_parts):return trial
        record.phase='PERFORMING';record.player_sources.append(request.request_id);record.character_sources.append(request.request_id)
        record.work_evidence.append(term.evidence);record.last_source=request.request_id;record.last_action='PARTICIPATE';record.awaiting='REVIEW';record.progress_requests=0;record.last_progress_turn=trial.final_story.turn_index;return trial
    from app.schemas.final_state import FinalAction
    from app.schemas.final_discussion import SocialMeaning
    kind='EVENT';outcome=bundle.final_policy.events[eid].positive
    if eid=='event_04_project_crisis' and term.kind=='WORK':
        from app.services.final_activity_evidence import current_joint_work
        if not current_joint_work(origin,request.message,term,reply,history):return trial
        kind='SOCIAL';outcome=None
        sem=sem.model_copy(update={'social':SocialMeaning(kind='solve_problem_together',evidence=term.evidence)})
    elif eid=='event_05_presentation' and term.kind=='REVIEW':
        outcome='successful' if re.search(r'성공|잘.{0,10}전달',term.character_evidence) else 'unsatisfactory' if re.search(r'아쉬|미흡|실수',term.character_evidence) else 'ordinary'
    elif term.kind not in {'REVIEW','ACKNOWLEDGE','PARTICIPATE'}:return trial
    reaction=selected.character_reaction
    if reaction=='NONE':
        from app.services.final_activity_evidence import completed_review
        if completed_review(origin,request.message,term,reply):reaction='ACCEPT'
    derived=selected.model_copy(update={'character_reaction':reaction,'action':FinalAction(type=kind,target_id=origin.scene.character_id if kind=='SOCIAL' else eid),
        'social_kind':'solve_problem_together' if kind=='SOCIAL' else None,'event_outcome':outcome,'discussion':sem})
    from app.services.final_director import FinalDirector
    token=_selected.set((origin.session_id,origin.state_version,term.event_id,term.evidence,reply))
    try:
        d={};result,_=FinalDirector().apply(origin,request,bundle,derived,history=history,diagnostics=d)
        proven=kind=='SOCIAL' or result_evidence(origin,bundle,request.message,derived)
    finally:_selected.reset(token)
    if not d['approved']:return trial
    if not proven:return trial
    result.final_story.progression=trial.final_story.progression
    entry=result.final_story.progression[eid];entry.phase='WORKING' if kind=='SOCIAL' else 'COMPLETED'
    if kind=='SOCIAL' and not result.final_story.facts.get('project_solution'):return trial
    if request.request_id not in entry.player_sources:entry.player_sources=(entry.player_sources+[request.request_id])[-16:]
    if request.request_id not in entry.character_sources:entry.character_sources=(entry.character_sources+[request.request_id])[-16:]
    entry.work_evidence=(entry.work_evidence+[term.evidence])[-8:];entry.last_source=request.request_id;entry.last_action=kind;entry.last_result=d['reason'];entry.deferred=False
    entry.awaiting='REVIEW' if kind=='SOCIAL' and re.search(r'확인|검토|어때|괜찮',reply) else None
    entry.progress_requests=0;entry.last_progress_turn=result.final_story.turn_index
    sync(result,request,bundle,prior=origin)
    return result
