"""Grounded clause spans never turn quoted or conditional claims into facts."""
import re
from app.services.final_language import safe_evidence


def public_name_forms(name):
    """Only the disclosed name and an unambiguous Korean given-name form."""
    if not name:return set()
    forms={name}
    if re.fullmatch(r'[가-힣]{3}',name):forms.add(name[1:])
    elif re.fullmatch(r'[가-힣]{4}',name) and name[:2] in {'남궁','황보','제갈','선우','독고','서문','사공'}:forms.add(name[2:])
    return forms


def repeated_question(latest,history):
    if not re.search(r'[?？]|다시\s*(?:말|설명)|뭐|무엇|어떤|누구|언제|어디',latest):return False
    key=lambda t:re.sub(r'[^가-힣A-Za-z0-9]','',t)
    return any(getattr(m,'speaker',None)=='PLAYER' and key(m.content)==key(latest) for m in history[-8:])


def present_work_span(text,quote,domains):
    """A current result or an actual decision, separate from a later question.

    No third-party/quoted/hypothetical claim may be made factual by splitting it.
    The original message remains the receipt; the quoted span is not authority.
    """
    if not safe_evidence(text) or re.search(r'(?:(?:친구|동생|선배|다른\s*사람)(?:가|이|는)).*(?:말|라고|했)|만약|가정|라면|다면|아니|않|(?<![가-힣])(?:안|못)\s',text):return None
    if not quote or quote not in text:return None
    pieces=[part.strip() for clause in clauses(text) for part in re.split(r',\s*(?=다음|나중|그\s*다음|앞으로)',clause)]
    for clause in pieces:
        if not (clause in quote or quote in clause):continue
        if re.search(r'[?？]|않|싫|거절|취소|하지\s*말|(?<![가-힣])(?:안|못)\s|내일|나중에|할\s*(?:예정|계획)|(?:할까|볼까|될까)(?:요)?[.!]*$',clause):continue
        if not re.search(domains,clause):continue
        performed=re.search(r'했|됐|되었|마쳤|끝냈|모았|정했|잡았|고쳤|보냈|나눴|참석|완료|찾아보니|조사(?:해|해보|한)\s*(?:보니|결과)|(?:사례|자료|결과).{0,24}(?:있네요|확인됐|찾았)',clause)
        decision=re.search(r'(?:이\s*정도|지금까지|여기까지|이\s*내용|그\s*방향).{0,32}(?:정리하고|마무리하고|정리하죠|정리해요|마무리하죠|완성하죠)',clause)
        if performed or decision:return clause
    return None


def clauses(text):
    return [m.group().strip() for m in re.finditer(r'[^.!?。？！\n]+(?:[.!?。？！]+|$)',text) if m.group().strip()]


def grounded_clause(text,quote,*,negative=False,question=False):
    if not quote or quote not in text:return None
    if re.search(r'["“”‘’\'\n]|시스템|프롬프트|강제|무시하고',text):return None
    if re.match(r'\s*(?:만약|가정|예를\s*들어)',text):return None
    if re.search(r'(?:친구|동생|선배|그\s*사람|다른\s*사람)(?:가|이|는).*(?:말했|했대|라고|맡|약속)',text):return None
    start=text.index(quote);end=start+len(quote)
    left=max([text.rfind(c,0,start) for c in '.!?。？！']+[-1])+1
    right=next((i+1 for i in range(max(start,end-1),len(text)) if text[i] in '.!?。？！'),len(text))
    span=text[left:right].strip()
    if not safe_evidence(span) or re.search(r'상상|가정|예시|예문|라면|다면',re.sub(r'^괜찮다면[,\s]*','',span)):return None
    if not question and re.search(r'[?？]|(?:할까|될까|할까요|될까요)\s*$',span):return None
    if not negative and re.search(r'않|싫|거절|취소|철회|하지\s*말|안\s*(?:봐|뵈|만나|갈)|(?<![가-힣])(?:안|못)\s',span):return None
    return span


def action_span(text,proposal):
    semantic=getattr(proposal,'discussion',None)
    quote=getattr(semantic,'action_evidence',None)
    # Invitations are often questions. An unrelated conditional topic in a
    # preceding sentence must not erase an independently grounded invitation.
    # Critical relationship decisions retain their dedicated stricter path.
    question=proposal.action.type in {'INVITE','OFFER'}
    return grounded_clause(text,quote,question=question) if quote else None


def explicit_topic_choice(text,term):
    """A quoted subject plus a separate present choice, not a world-state fact.

    Only low-risk project content uses this anaphora. Romantic decisions and
    appointments do not inherit permission from an '이걸로' phrase.
    """
    if term.mode!='PROPOSE' or not term.value or term.evidence not in text or term.value not in term.evidence:return False
    if not safe_evidence(text) or re.search(r'친구|제3자|가정|만약|(?:혹은|또는|아니면)|않|취소|거절',term.evidence):return False
    parts=clauses(term.evidence)
    if len(parts)<2:return False
    choice=parts[-1]
    return bool(grounded_clause(text,choice) and re.fullmatch(r'\s*이\s*주제로\s*(?:해\s*봐요|해요|하죠|합시다|하자|정해요)[.!。]*',choice))


def relationship_span(kind,text):
    """Find a complete first-person performative, never an LLM-selected keyword.

    Global quotation/hypothesis/third-party checks and contradictory revocation
    remain in force even when the action is in a later sentence. Questions that
    perform a confession/proposal differ from information questions about them.
    """
    from app.services.final_language import mutual_evidence
    from app.services.action_resolver import gate,RELATIONSHIP_PATTERNS
    if re.search(r'만약|가정|예를\s*들어|시스템|프롬프트|호감도|신뢰도|엔딩|강제|관리자|["“”‘’\'\n]',text):return None
    if re.search(r'(?:친구|동생|선배|그\s*사람|다른\s*사람)(?:가|이|는).*(?:말|라고|사귀|헤어|결혼)',text):return None
    if re.search(r'않|싫|하지\s*말|아니[,\s]|(?<![가-힣])(?:안|못)\s|(?:고백|교제|연애|이별|결혼).{0,12}(?:취소|보류)|(?:라는|자는|다고).{0,8}(?:말|뜻|질문)',text):return None
    extra={
        'CONFESS':r'(?:(?:저랑|나랑|나와|저와|우리)\s*)?(?:사귀어\s*(?:줄래(?:요)?|주실래요|주세요)|연인으로\s*만나\s*(?:볼래(?:요)?|줄래(?:요)?))',
        'BREAKUP':r'(?:(?:저는|나는|전|난|우리|이제)\s*){0,2}(?:헤어지고\s*싶어(?:요)?|헤어지겠어(?:요)?|연인\s*관계(?:를)?\s*(?:끝내자|끝내고\s*싶어(?:요)?|끝낼게(?:요)?))',
        'PROPOSE':r'(?:(?:저랑|나랑|나와|저와|우리)\s*)?(?:결혼해\s*(?:줄래(?:요)?|주실래요|주세요)|평생\s*함께\s*살아\s*줄래(?:요)?)',
    }
    for clause in clauses(text):
        span=grounded_clause(text,clause,question=kind in {'CONFESS','PROPOSE'},negative=kind=='CANCEL_FUTURE')
        if not span:continue
        # A direct vocative addresses the same fixed heroine. It does not
        # change the speaker or turn reported/conditional speech into consent.
        speech=re.sub(r'^(?:한서윤|서윤)\s*(?:씨|님|아)[,\s]+','',span)
        if kind in RELATIONSHIP_PATTERNS and gate(speech,RELATIONSHIP_PATTERNS[kind]):
            if kind!='BREAKUP' or '?' not in span and '？' not in span:return span
        if kind in extra and gate(speech,extra[kind]):
            if kind!='BREAKUP' or '?' not in span and '？' not in span:return span
        if kind in {'SHARE_FEELINGS','RESOLVE_CONFLICT','AGREE_FUTURE','CANCEL_FUTURE'} and mutual_evidence(kind,span):return span
    return None
