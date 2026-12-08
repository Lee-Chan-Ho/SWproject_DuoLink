"""Source-bound evidence for low-risk authored activities, never relationship consent.

The model supplies meaning; this module verifies source scope, agency and present
participation. It deliberately does not try to conjugate every Korean work verb.
"""
import re
from app.services.final_language import safe_evidence

TASK = r'자료|디자인|발표|문서|글씨|사진|배치|사례|내용|수정|보완|작업|화면|설명|색상'
PERFORMED = r'[가-힣]+(?:[았었였했췄꿨렸쳤봤]|꾼|춘|친|본|린|인|한)(?:어요|습니다|고|것|\s|[.!]|$)|[가-힣]+(?:해|고|어|아)\s*보니'


def short_acceptance(text):
    # Short combinations of affirmative speech acts, rather than exact
    # sentences. A saved, unique current task offer is still mandatory.
    parts=re.sub(r'[\s,.!！]+','',text)
    return bool(parts and len(parts)<=48 and re.fullmatch(r'(?:(?:네|응|좋아요|좋죠|그래요|알겠어요|그럼|그러면|그렇게|같이|함께|해요|해보죠|합시다|할게요))+',parts))


def joint_request(text):
    """A present cooperative speech act, possibly outside the selected quote."""
    from app.services.final_evidence import clauses
    def present_request(part):
        if re.search(r'(?:좋아해|싫어해|원해|바라|생각해|느껴|기대해|필요해|예뻐)(?:요|죠)[.!\s]*$',part):return False
        if re.search(r'(?:봐요|해요|하죠|보죠|봅시다|합시다|하자|보자|할게요)[.!\s]*$',part):return True
        # Ordinary Korean polite predicates (다듬어요/맞춰요/옮겨요) are not
        # all conjugations of 하다/보다. Require an actual task object plus
        # collective agency, not a positive adjective or a wish/assessment.
        # The typed CURRENT activity, NPC participation, place and current
        # authored task are independently checked by current_joint_work.
        return bool(re.search(r'(?:'+TASK+r')[가-힣\s]{0,16}(?:을|를)\s*',part)
            and not re.search(r'좋아|싫어|원해|바라|생각|느껴|기대|필요|예뻐',part)
            and re.search(r'[가-힣]+(?:어요|아요|여요|워요|춰요|겨요|죠)[.!\s]*$',part))
    return any(source_span(text,part) and re.search(r'함께|같이|우리',part) and
        not re.search(r'[?？]|(?:하|주|되)면(?!서)|싶|좋겠|했으면',part) and present_request(part)
        for part in clauses(text))


def npc_joint_voice(text,quote,player_evidence):
    if re.search(r'함께|같이|우리',quote):return True
    # Korean hortatives can omit "we". The actual current player request
    # supplies that subject; a directed "하세요"/solo assignment does not.
    from app.services.final_evidence import clauses
    parts=[quote]+[p for p in clauses(quote) if source_span(text,p)]
    return bool(re.search(r'같이|함께|우리',player_evidence) and
        any(not re.search(r'혼자|하세요|해\s*주세요|해\s*보세요',p) and
        re.search(r'(?:해|봐|하|보)(?:요|죠|자)[.!\s]*$|[가-힣]{2,}(?:자|죠|합시다|봅시다)[.!\s]*$',p) for p in parts))


def source_span(text, quote):
    if not quote or quote not in text or not safe_evidence(text):
        return None
    # A quoted/conditional source cannot become factual by selecting its interior.
    if re.search(r'["“”‘’\'\n]|만약|가정|예를\s*들어|(?:친구|동생|선배|제3자|다른\s*사람)(?:가|이|는)', text):
        return None
    start = text.index(quote)
    left = max([text.rfind(c, 0, start) for c in '.!?。？！'] + [-1]) + 1
    end = start + len(quote)
    right = next((i + 1 for i in range(end - 1, len(text)) if text[i] in '.!?。？！'), len(text))
    span = text[left:right].strip()
    if re.search(r'라면|다면|(?:라고|다고)\s*(?:말|했|들)|내일|나중|예정|계획|취소|철회|싫|거절|지\s*(?:말|마(?:요|세요|라))|말고', span):
        return None
    # Negating further work is not denying work already performed. Keep that
    # observation separate; it alone is not evidence of an executed activity.
    without_extra = re.sub(r'(?:더|추가로)\s*(?:수정|손보|고치|작업)[^.!?]{0,14}않아도', '', span)
    if re.search(r'않|아니|(?<![가-힣])(?:안|못)\s', without_extra):
        return None
    return span


def participation_span(text,quote):
    """Bind a present cooperative clause within the model's quoted range.

    Whole-source quotation/hypothesis/third-party guards are still checked by
    source_span. An observation denying readability in another sentence is
    distinct from denying the subsequent voluntary activity.
    """
    if not quote or quote not in text:return None
    from app.services.final_evidence import clauses
    candidates=[part for part in clauses(text) if (part in quote or quote in part)
        and source_span(text,part) and joint_request(part)]
    return candidates[0] if len(candidates)==1 else source_span(text,quote)


def completed_review(state,text,term,reply):
    """A bounded review of already executed joint work, never work by plan."""
    record=state.final_story.progression.get(term.event_id)
    if (term.event_id!='event_04_project_crisis' or term.kind!='REVIEW' or not state.final_story.facts.get('project_solution')
        or not record or record.phase!='WORKING' or record.deferred or term.actor not in {None,'player','shared'}
        or term.mode in {'FUTURE','HYPOTHETICAL','DENIED'}):return False
    player=source_span(text,term.evidence);character=source_span(reply,term.character_evidence)
    if not player or not character or re.search(r'[?？]',player+character):return False
    inspected=bool(re.search(r'(?:확인|검토)(?:했|한|해\s*보니)',player))
    readiness=bool(re.search(r'자료|발표|준비|수정',player))
    # The optional quote can identify just the NPC's first acknowledgment.
    # Bind corroboration in another independent clause of this same selected
    # reply, rather than requiring a model to quote every relevant sentence.
    # A future/refused/unresolved review must not become a positive result.
    if re.search(r'(?:확인|검토|마무리|준비).{0,16}(?:안\s*(?:됐|했|하)|못\s*(?:했|하)|않았|않겠|보류|취소)|아직.{0,20}(?:문제|미완|부족|안\s*됐)',reply):return False
    from app.services.final_evidence import clauses
    parts=[character]+[p for p in clauses(reply) if source_span(reply,p) and not re.search(r'[?？]',p)]
    npc_done=any(re.search(r'(?:확인|검토)(?:했|한|해\s*보니)',p) for p in parts)
    npc_now=any(re.search(r'(?:이\s*자료|발표\s*준비).{0,24}마무리(?:해요|하자|하죠)',p) for p in parts) and bool(re.search(r'네|좋아요|좋아|함께|같이',reply))
    return inspected and readiness and (npc_done or npc_now)


def current_joint_work(state, text, term, reply, history):
    player = source_span(text, term.evidence)
    character = source_span(reply, term.character_evidence)
    if not player or not character:
        return False
    # A model may quote both a design question and a separate present joint
    # request. Validate the complete independent request against the original
    # source instead of treating punctuation in another clause as its mood.
    if re.search(r'[?？]',player):
        from app.services.final_evidence import clauses
        independent=[part for part in clauses(player) if source_span(text,part) and joint_request(part)]
        if len(independent)!=1:return False
        player=independent[0]
    if re.search(r'(?:아니|역시|생각해\s*보니).{0,24}(?:싫|그만|안\s*할|하지\s*않)|(?:작업|수정|협업).{0,12}(?:취소|보류|미루)', text):
        return False
    if getattr(term, 'actor', None) not in {None, 'player', 'shared'}:
        return False
    if getattr(term, 'mode', None) in {'FUTURE', 'HYPOTHETICAL', 'DENIED'}:
        return False
    record = state.final_story.progression.get(term.event_id)
    recent = history[-1] if history else None
    competing=bool(state.pending_actions or record and any(o.status=='PROPOSED' and o.source_request_id==record.last_source for o in state.final_story.discussion.offers))
    pending = bool(not competing and record and record.awaiting == 'WORK' and recent and
                   recent.speaker == 'CHARACTER' and recent.turn_id == record.last_source)
    short_accept = short_acceptance(text)
    if short_accept:
        return pending and bool(re.search(TASK, recent.content))
    # The player must participate, rather than instruct the NPC to work alone.
    own = bool(re.search(r'저는|제가|나는|내가|우리|함께|같이|저도|나도', player))
    if not own or not (pending and re.search(TASK,recent.content) or re.search(TASK,text) and re.search(TASK,reply)):
        return False
    if re.search(r'[?？]|(?:할까|볼까|될까)(?:요)?[.!]*$', player):
        return False
    # A desire or an NPC-only plan is not present participation. A selected
    # cooperative proposal may authorize the system's bounded work scene now.
    # A descriptive opinion about the materials is not participation. The
    # source needs a performed predicate, a present joint action, or a current
    # saved offer plus an explicit acceptance. Do not use a per-verb dictionary.
    from app.services.final_evidence import clauses
    statements=[part for part in clauses(player) if not re.search(r'[?？]|싶|좋겠|언젠가|했으면',part)]
    performed = any(re.search(PERFORMED,part) for part in statements)
    joint_now = joint_request(text)
    if not (performed or joint_now or pending and re.search(r'좋아요|좋죠|동의|그렇게|할게', player)):
        return False
    return bool(npc_joint_voice(reply,character,text) or
        (joint_now or performed and re.search(PERFORMED,character)) and re.search(r'저도|제가|저는',character))
