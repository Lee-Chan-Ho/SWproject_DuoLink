"""Bounded dialogue references. Authoritative agreements remain in their existing ledgers."""
import re
from app.services.final_safety import local_reason


def conversation_context(state,bundle):
    from app.services.final_discussion import context
    from app.services.final_guidance import progress_context
    f=state.final_story;d=f.discussion
    active=[a for a in d.appointments if a.status not in {'CANCELLED','COMPLETED'}]
    missing={}
    for a in active:
        missing[a.appointment_id]=[name for name,ok in (
            ('날짜',a.day is not None),('시각/시간대',a.minute is not None or a.time_band is not None),
            ('장소',bool(a.location_id)),('목적',bool(a.purpose)),
            ('플레이어 동의','player' in a.accepted_by),('서윤 동의','character' in a.accepted_by)) if not ok]
    return dict(topic=d.conversation_topic,last_character_question=d.last_question,
        unanswered_question=d.unanswered_question,last_player_question=d.last_player_question,
        pending_roles=f.project.proposed_roles,pending_topic=f.project.proposed_topic,
        agreements=context(state),missing_appointment_slots=missing,
        current_location=next(p.name for p in bundle.locations if p.location_id==state.scene.location_id),
        progress=progress_context(state,bundle))


def update_conversation(state,request,reply):
    d=state.final_story.discussion
    if d.scene_event_id!=state.story.active_event_id:
        d.scene_event_id=state.story.active_event_id;d.event_started_turn=state.final_story.turn_index
    d.last_player_question=request.message[-300:] if '?' in request.message or re.search(r'언제|어디|몇\s*시|어때',request.message) else None
    questions=re.findall(r'[^.!?。？！]+[?？]',reply)
    d.last_question=questions[-1].strip()[-300:] if questions else None
    d.unanswered_question=d.last_question
    d.question_source=request.request_id if questions else None
    if d.appointments and re.search(r'약속|내일|만나|시간|장소|몇\s*시',request.message+reply):
        d.conversation_topic='meeting'
    elif re.search(r'과제|발표|자료|주제|역할',request.message+reply):d.conversation_topic='project'
    else:d.conversation_topic='ordinary'


def semantic_event(state,bundle,text,proposal,history=()):
    """Verify direct current action evidence; the Director still checks every event rule.

    Do not reconstruct the LLM's entire meaning with sentence templates. Check
    provenance, actor, action tense/domain and the *current positive* outcome.
    Decline/conflict/romantic consent retain the dedicated stronger validators.
    """
    term=proposal.discussion.event_progress if proposal.discussion else None
    target=proposal.action.target_id
    if target!=state.story.active_event_id or target not in bundle.final_policy.events:return False
    rule=bundle.final_policy.events[target]
    if proposal.event_outcome!=rule.positive:return False
    if term and (term.event_id!=target or term.outcome_id!=proposal.event_outcome):return False
    from app.services.final_event_evidence import contextual_event
    if contextual_event(state,bundle,text,proposal,history):return True
    if target=='event_06_personal_meeting':return False
    if target=='event_01_first_meeting' and term:
        from app.services.final_evidence import clauses,grounded_clause
        if term.actor!='player' or proposal.character_reaction not in {'ACCEPT','NONE'} or not term.evidence or term.evidence not in text:return False
        # A name introduction and a greeting can share the model's quote.
        # Test each actual greeting clause against the complete original source;
        # an unrelated "이름이라고" must not turn it into reported speech.
        return any((part in term.evidence or term.evidence in part) and grounded_clause(text,part)
            and re.search(r'안녕하세요|반갑습니다|반가워요|반갑네요',part)
            and not re.search(r'인사.{0,12}(?:예시|뜻|말|설명)|라는|라고',part) for part in clauses(text))
    if target=='event_09_job_offer' and proposal.character_reaction in {'ACCEPT','NONE'}:
        # Congratulations acknowledge the current authored news; they are not
        # a bilateral consent request. Optional duplicate evidence annotations
        # and a routine NONE stance must not suppress an actual acknowledgment.
        from app.services.final_evidence import clauses,grounded_clause
        if term and (term.actor not in {'player','shared'} or term.evidence not in text):return False
        quote=term.evidence if term else text
        return any((part in quote or quote in part) and grounded_clause(text,part)
            and re.search(r'합격|취업',part) and re.search(r'축하(?:해|하자|합시다|할게)',part)
            and not re.search(r'했으면|좋겠|라고|바라|싶|해\s*줘|(?:하|되)면(?=$|[\s,])',part) for part in clauses(text))
    if target=='event_07_feelings':
        # Sharing one's actual values is already a disclosure; a subsequent
        # wish/question is not its only evidence. This does not establish a
        # confession, dating consent, reconciliation or future agreement.
        from app.services.final_evidence import clauses,grounded_clause
        def own_view(source,quote):
            if not quote or quote not in source:return False
            for part in clauses(source):
                if not (part in quote or quote in part) or not grounded_clause(source,part):continue
                if re.search(r'싶|좋겠|예정|계획|할\s*거',part):continue
                if (re.search(r'저는|제가|나는|내가|나도|저도|제\s*마음|내\s*마음',part)
                    and re.search(r'사람|서로|함께|관계|속마음|마음|솔직|가치관',part)
                    and re.search(r'좋|편안|편하|소중|중요|믿|기쁘|기뻐|느끼|느껴',part)):return True
            return False
        return bool((term is None or term.actor in {'player','shared'}) and proposal.character_reaction=='ACCEPT'
            and own_view(text,term.evidence if term else text) and own_view(proposal.reply,proposal.reply))
    if target=='event_10_future_plans' and proposal.character_reaction=='ACCEPT':
        # Respect for each other's career is a current commitment, including
        # Korean connective predicates. It is not the chapter-six marriage pact.
        from app.services.final_evidence import clauses,grounded_clause
        quote=term.evidence if term else text
        for part in clauses(text):
            if not (part in quote or quote in part) or not grounded_clause(text,part):continue
            if re.search(r'라고|다는|는지|싶|좋겠|바라|(?:응원|존중|지지)해\s*(?:줘|주세요|줄래|주면)|(?:하면|라면|다면)(?=$|[\s,.!?])',part):continue
            if (re.search(r'서로|우리|네\s|네가|너의|서윤',part) and re.search(r'진로|미래|직장|선택|일정',part)
                and re.search(r'(?:존중|응원|지지)(?:하|해|할)',part)):return True
        return False
    if target=='event_11_relationship_crisis' and (term is None or term.actor=='shared') and proposal.character_reaction=='ACCEPT':
        # Concrete two-speaker communication commitments, not a request to
        # declare the conflict solved. Misconduct still needs actual repair.
        f=state.final_story
        if term and term.evidence not in text:return False
        if proposal.discussion and any(getattr(proposal.discussion,k) for k in ['meeting','reference','movement','roles','topic','offers']):return False
        if f.faults and (not all(x in f.apologized for x in f.faults) or not f.facts.get('improved')):return False
        from app.services.final_evidence import clauses,grounded_clause
        def commitment(source,quote,character=False):
            for part in clauses(source):
                if not (part in quote or quote in part) or not grounded_clause(source,part):continue
                if re.search(r'싶|좋겠|해\s*줘|해주세요|알려\s*줘',part):continue
                if character and not re.search(r'나도|저도|우리|서로',part):continue
                if character and re.search(r'나도|저도',part) and re.search(r'그렇게|말한\s*대로|그\s*방법',part) and re.search(r'(?:할게|할게요|하자|해요)[.!\s]*$',part):return part
                if (re.search(r'연락|일정|시간|이유|진로|고민',part)
                    and re.search(r'알려|듣|말|이야기|배려|맞춰|조율|지키|지킬',part)
                    and re.search(r'(?:[가-힣]+게(?:요)?|하자|해요|하죠|가자)[.!\s]*$',part)):return part
            return None
        # The optional model quote may select the plan's summary. Independently
        # scan the actual message for its concrete voluntary commitment; never
        # borrow an older utterance, private profile or invented evidence.
        player=commitment(text,text);character=commitment(proposal.reply,proposal.reply,True)
        # A clear assent can refer to the one concrete plan just stated; the
        # character need not recite its slots. Acknowledgment alone and a later
        # contradictory refusal are not agreement.
        if player and not character and not re.search(r'거절|싫|보류|(?:동의|찬성|그렇게).{0,20}(?:못|않|어렵|어려)',proposal.reply):
            from app.services.final_offer_evidence import simple_acceptance
            character=next((part for part in clauses(proposal.reply) if grounded_clause(proposal.reply,part)
                and simple_acceptance(part) and re.search(r'좋|동의|그렇게|그걸로|말한\s*대로|그러죠',part)),None)
        if player and character:
            from app.services.final_debug import event
            event('validated_event_source',event_id=target,player_source=player,character_source=character)
            return True
        return False
    if target=='event_12_graduation' and proposal.character_reaction in {'ACCEPT','NONE'}:
        # Keep the prior physical-performance boundary when sharing the source
        # frame code. A future plan/forged quote is not attended graduation.
        from app.services.final_evidence import clauses,grounded_clause
        if state.final_story.remote or term and (not term.evidence or term.evidence not in text):return False
        if re.search(r'거절|취소|철회|(?:만남|참석|회상|응원|존중).{0,16}(?:않|못|싫)|하지\s*말',text):return False
        if re.search(r'거절|싫|보류|(?:같이|함께|만남|참석|응원).{0,16}(?:않|못)|하지\s*말',proposal.reply):return False
        return any(grounded_clause(text,p) and not re.search(r'나중|내일|다음\s*주|언젠가|앞으로|싶|좋겠|예정|계획|(?:라는|다고|다며|했대)',p)
            and re.search(r'졸업식',p) and re.search(r'참석했|마쳤|끝났|함께.{0,10}참석(?:해요|하자)',p) for p in clauses(text))
    if target=='event_16_anniversary' and (term is None or term.actor in {'player','shared'}) and proposal.character_reaction in {'ACCEPT','NONE'}:
        from app.services.final_evidence import clauses,grounded_clause
        quote=term.evidence if term else text
        if quote not in text:return False
        for part in clauses(text):
            if not (part in quote or quote in part) or not grounded_clause(text,part):continue
            if (re.search(r'우리|함께|오늘',part) and '기념일' in part and
                re.search(r'축하(?:해|하자|합시다|할게)|함께.{0,15}보내(?:자|요)',part)):
                return bool(re.search(r'기념일|축하|고마|소중|함께|좋|웃',proposal.reply)
                    and not re.search(r'싫|거절|보류|(?:축하|같이|함께).{0,10}(?:않|못)',proposal.reply))
        return False
    if term is None:return False
    # Critical mutual consent/negative decisions are never inferred by this path.
    domains={
        'event_03_first_project':r'자료|사례|조사|과제|주제|구성|준비',
        'event_04_project_crisis':r'디자인|수정|보완|문제|자료',
        'event_05_presentation':r'발표',
        'event_06_personal_meeting':r'만남|시간|데이트|오늘',
        'event_09_job_offer':r'취업|합격|진로|회사|소식',
        'event_10_future_plans':r'진로|미래|직장|선택',
        'event_12_graduation':r'졸업',
        'event_13_last_campus':r'캠퍼스|추억|학교',
        'event_15_new_life':r'직장|생활|회사',
        'event_16_anniversary':r'기념일|2년|이 년',
    }
    if term.event_id not in domains:return False
    if term.event_id=='event_03_first_project':
        from app.services.final_evidence import present_work_span
        if present_work_span(text,term.evidence,domains[term.event_id]):return True
    from app.services.final_evidence import grounded_clause
    span=grounded_clause(text,term.evidence)
    if not span or local_reason(span) or re.search(r'친구|그 사람|제삼자|할\s*예정|할\s*계획|나중에|내일|언젠가',span):return False
    if not re.search(domains[term.event_id],span):return False
    return bool(re.search(r'했|됐|되었|마쳤|끝냈|모았|정했|잡았|고쳤|보냈|나눴|참석|완료|응원해|존중해|축하해|함께.{0,20}(?:보자|봐요|비교해요|정리해요|걷자|돌아봐요)',span))



def clarification(state,bundle,latest):
    """Only on invalid drafts: answer from known facts or ask for the actual missing slot."""
    from app.services.final_discussion import appointment_for,clock_minute
    a=appointment_for(state)
    if a and (clock_minute(latest) is not None or re.search(r'만나|약속|내일|시간|몇\s*시|어디|장소|동의|다음',latest)):
        names={p.location_id:p.name for p in bundle.locations}
        date='오늘' if a.day==state.final_story.day else '내일' if a.day==state.final_story.day+1 else f'이야기 {a.day}일째' if a.day is not None else None
        when=f'{a.minute//60:02}:{a.minute%60:02}' if a.minute is not None else {'morning':'오전','afternoon':'오후','evening':'저녁','night':'밤'}.get(a.time_band)
        details=' '.join(v for v in [date,when,names.get(a.location_id)] if v)
        if a.status=='CONFIRMED':return f'{details}에서 만나기로 정했어요. 지금 이야기를 더 나누어도 좋아요.'
        missing=[]
        if a.day is None:missing.append('날짜')
        if a.minute is None and a.time_band is None:missing.append('시간')
        if not a.location_id:missing.append('장소')
        if not a.purpose:missing.append('만날 목적')
        if missing:return f'{details} 만남을 의논하고 있어요. '+', '.join(missing)+'부터 정해 볼까요?'
        return f'{details} 만남을 제안한 상태예요. 아직 서로 수락한 약속은 아니에요.'
    return None
