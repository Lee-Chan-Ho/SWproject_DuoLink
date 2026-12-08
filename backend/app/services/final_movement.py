"""Source-bound movement phases. A proposal is never a travel permission."""
import re
from app.services.final_evidence import clauses,grounded_clause

MOTION=r'출발|이동|떠나|가자|가요|가죠|갈게|갑시|갈까|갈래|가서|가보|가\s*보'
REFUSAL=r'싫|거절|취소|철회|(?:이동|출발|가|갈)[^.!?。？！]{0,12}지\s*(?:않|말|마)|(?:안|못)\s*(?:가|갈|이동|출발)'


def agreement(state,pending):
    record=state.final_story.promises.get(pending.action_id)
    return bool(record and record.target_id==pending.target_id and record.status==pending.status
        and record.deadline>=state.final_story.day and
        (pending.status=='PROPOSED' and not record.accepted or pending.status=='ACCEPTED' and record.accepted))


def delivered_offer(state,pending):
    return any(o.kind=='movement' and o.source_request_id==pending.action_id
        and o.location_id==pending.target_id and o.status in {'PROPOSED','ACCEPTED'}
        for o in state.final_story.discussion.offers)


def focused_offer(pending,place,history):
    recent=history[-1] if history else None
    return bool(recent and recent.speaker=='CHARACTER' and
        (recent.turn_id==pending.action_id or place.name in recent.content and re.search(MOTION,recent.content)))


def simple_assent(span):
    compact=re.sub(r'[\s,.!！]+','',span)
    return bool(compact and re.fullmatch(r'(?:(?:네|응|그래|그래요|그러자|그러죠|좋아|좋아요|좋죠|그렇게해요|알겠어요|동의해요|그럼|그러면|같이|함께|가요|가자))+',compact))


def simple_refusal(span):
    return bool(re.fullmatch(r'(?:아니요?|싫어(?:요)?|다음에(?:요)?|이번에는\s*됐어요)[.!！\s]*',span.strip()))


def invitation(span,place):
    return bool(place.name in span and (re.search(MOTION,span) or
        re.search(r'같이|함께|우리',span) and re.search(r'에서.{0,16}(?:과제|준비|논의|이야기)',span)))


def movement_span(state,bundle,text,quote,intent,target):
    if not quote or quote not in text:return None
    place=next((p for p in bundle.locations if p.location_id==target),None)
    if not place:return None
    # Preserve the complete original source for quotation, hypothesis and
    # third-party checks, while an unrelated reassurance is not a travel veto.
    if intent not in {'DECLINE','CANCEL'} and re.search(REFUSAL,text):return None
    for part in clauses(text):
        if not(part in quote or quote in part):continue
        span=grounded_clause(text,part,question=intent in {'INVITE','OFFER'},negative=intent in {'DECLINE','CANCEL'})
        if not span:continue
        if re.search(r'지\s*(?:않|말|마)|나중|내일|모레|예정|계획|싶|좋겠|(?:다|라)면',span) and intent not in {'DECLINE','CANCEL'}:continue
        from app.services.final_discussion import relative_day
        if intent not in {'DECLINE','CANCEL'} and relative_day(span) not in {None,0}:continue
        named=[p.location_id for p in bundle.locations if p.name in span]
        others=[p for p in bundle.locations if p.location_id in named and p.location_id not in {target,state.scene.location_id}]
        if any(not re.search(re.escape(p.name)+r'\s*(?:말고|대신)',span) for p in others):continue
        if named and target not in named:continue
        if re.search(r'왜|궁금|방법|위치|주소|가는\s*길|어떻게|어디|반영',span):continue
        if intent=='DEPART' and re.search(r'갔|다녀왔|(?:이동|출발|도착).{0,4}(?:했|했던|하던)',span):continue
        if intent in {'ACCEPT','DECLINE','CANCEL'} or re.search(MOTION,span) or intent in {'INVITE','OFFER'} and invitation(span,place):return span
    return None


def resolve_movement(state,bundle,text,semantic,history,*,fallback=False):
    meaning=semantic.movement if semantic else None
    pendings=[p for p in state.pending_actions if p.action_type=='MOVE']
    pending=pendings[0] if len(pendings)==1 else None
    if not meaning:
        if not fallback or not pending:return None
        # A short actual departure can refer only to the one saved current pact.
        target=pending.target_id;quote=text
        intent=('DEPART' if pending.status=='ACCEPTED' and re.search(MOTION,text) else 'ACCEPT') if simple_assent(text) else 'DECLINE' if simple_refusal(text) or re.search(REFUSAL,text) else 'DEPART'
    else:target=meaning.location_id;quote=meaning.evidence;intent=meaning.intent
    span=movement_span(state,bundle,text,quote,intent,target)
    if not span:return None
    place=next(p for p in bundle.locations if p.location_id==target)
    matching=pending and pending.target_id==target
    valid=matching and agreement(state,pending)
    if matching and intent in {'ACCEPT','DECLINE','CANCEL'} and (simple_assent(span) or simple_refusal(span)) and not focused_offer(pending,place,history):return None
    if intent in {'DECLINE','CANCEL'}:
        if matching and (re.search(REFUSAL,span) or simple_refusal(span)):return dict(type='DECLINE',target=target,reason='verified_current_movement_refusal')
        return None
    if intent=='ACCEPT':
        if valid and pending.status=='PROPOSED' and (simple_assent(span) or place.name in span and re.search(r'좋|동의|그렇게|가자|갈까|갈래|가요',span)):
            return dict(type='ACCEPT',target=target,reason='verified_saved_movement_acceptance')
        return None
    if intent in {'INVITE','OFFER'}:
        if not invitation(span,place):return None
        if matching:
            if not valid:return dict(type='INVITE',target=target,reason='movement_requires_new_agreement') if intent=='INVITE' else None
            # Re-proposing the same destination acknowledges the existing NPC
            # offer rather than being rejected as a competing new pending.
            return dict(type='ACCEPT' if pending.status=='PROPOSED' else 'INVITE',target=target,reason='same_movement_agreement')
        replace=bool(pending and re.search(r'말고|대신|바꾸|변경|취소',span))
        return dict(type='INVITE' if intent=='INVITE' else 'OFFER',target=target,reason='semantic_invitation_evidence',replace_pending=replace)
    if intent=='DEPART':
        if re.search(r'[?？]',span) or not re.search(MOTION,span):return None
        if valid:
            if pending.status=='PROPOSED' and not delivered_offer(state,pending):return None
            return dict(type='MOVE',target=target,reason='semantic_departure_evidence',accept_current_offer=pending.status=='PROPOSED')
        if not pending and place.name in span and re.search(r'함께|같이|우리',span):
            return dict(type='INVITE',target=target,reason='departure_without_pact_is_invitation')
    return None


def feedback(state,bundle,decision,latest):
    """Plain world-facing recovery, never a fabricated explanation of a bug."""
    if decision.get('approved'):return None
    from app.services.final_discussion import relative_day
    if relative_day(latest) not in {None,0} or re.search(r'나중|예정|계획|싶|좋겠',latest):return None
    if not(re.search(MOTION,latest) or re.search(r'왜.{0,30}(?:장소|도서관|이동)|장소.{0,20}(?:아니|그대로)',latest)):return None
    here=next(p.name for p in bundle.locations if p.location_id==state.scene.location_id)
    pending=next((p for p in state.pending_actions if p.action_type=='MOVE'),None)
    if pending:
        place=next(p.name for p in bundle.locations if p.location_id==pending.target_id)
        if not agreement(state,pending):return f'지금은 {here}에 있어요. 이전 이동 약속은 다시 정해야 해요. 어디로 함께 갈까요?'
        if pending.status=='PROPOSED':return f'지금은 {here}에 있어요. {place}까지 함께 갈지 먼저 정해요.'
        return f'지금은 {here}에 있어요. {place}에 함께 가기로 했으니 준비되면 출발해요.'
    from app.services.final_guidance import route_answer
    return route_answer(state,bundle,latest)
