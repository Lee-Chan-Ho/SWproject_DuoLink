"""Acceptance refers to a delivered proposal object, not a positive substring.

These checks concern ordinary project/calendar/travel negotiations only. They
never authorize dating, reconciliation, marriage or an ending.
"""
import re
from app.services.final_evidence import grounded_clause


def simple_acceptance(span):
    value=span.strip().strip('.!?。！？')
    if re.fullmatch(r'네|응|그래요|좋아|좋아요|좋죠|알겠어요|그렇게\s*해요|동의해요|그러죠|괜찮아요',value):return True
    value=re.sub(r'^(?:(?:네|응|그럼|그러면|저는|나는|저도|나도|그건|그거는)[,\s]+){0,3}','',value)
    return bool(re.match(r'^(?:좋아요|좋아|좋죠|좋습니다|괜찮아요|그렇게\s*(?:해요|하죠)|그걸로\s*(?:해요|하죠|할까요)|동의해요|동의해|(?:아까\s*)?말한\s*대로\s*하죠|그러죠|맞아요|알겠어요)(?=$|[,.!\s])',value))


def literal_name(value):
    return r'\s*'.join(re.escape(c) for c in value if not c.isspace())


def named_acceptance(state,offer,text,evidence,bundle=None):
    span=grounded_clause(text,evidence)
    if not span:return False
    if re.search(r'말고|아니라|대신|또는|혹은|아니면',span):return False
    if offer.kind=='topic' and offer.topic:
        # A full named selection, not a question, hypothetical or a preference
        # about unrelated content. No semantic similarity or substring match.
        prefix=r'(?:(?:네|좋아요|그럼|아까\s*말한|방금\s*말한)[,\s]*){0,2}(?:주제는\s*)?'
        ending=r'(?:을|를)?\s*(?:주제로|으로|로)\s*(?:해요|해\s*봐요|하죠|정해요|진행해요|합시다|하자)[.!。]*'
        return bool(re.fullmatch(prefix+literal_name(offer.topic)+ending,span,re.I))
    if offer.kind=='roles':
        from app.services.final_project import role_evidence,FIRM
        roles=role_evidence(span)
        return bool(roles and FIRM.search(span) and set(roles)<=set(offer.roles) and all(offer.roles[k]==v for k,v in roles.items()))
    if offer.kind=='meeting':
        from app.services.final_discussion import clock_minute,relative_day
        appointment=next((a for a in state.final_story.discussion.appointments if a.appointment_id==offer.appointment_id),None)
        if not appointment:return False
        minute=clock_minute(span);offset=relative_day(span)
        named=False
        if minute is not None:
            if appointment.minute!=minute:return False
            named=True
        if offset is not None:
            if appointment.day!=state.final_story.day+offset:return False
            named=True
        if bundle:
            mentioned=[p.location_id for p in bundle.locations if p.name in span]
            if mentioned:
                if set(mentioned)!={appointment.location_id}:return False
                named=True
        return named and bool(re.search(r'(?:좋아요|좋죠|괜찮아요|동의해요)[.!。]*$',span))
    if offer.kind=='movement' and bundle:
        place=next((p for p in bundle.locations if p.location_id==offer.location_id),None)
        return bool(place and re.fullmatch(r'(?:학교\s*|교내\s*)?'+literal_name(place.name)+r'(?:이|가|로|으로)?\s*(?:좋아요|좋죠|괜찮아요)[.!。]*',span))
    return False
