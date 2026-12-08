"""Semantic suggestions remain untrusted; this module checks evidence and state.

ProjectAgreement owns confirmed project facts. Offers are provenance snapshots;
appointments own calendar facts. Dialogue history is never a second fact store.
"""
import hashlib
import re
from collections import deque

from app.schemas.final_discussion import Appointment, SavedOffer
from app.services.final_language import safe_evidence
from app.services.final_project import role_evidence

TASKS = {
    'research': r'자료|조사|정보.{0,8}(?:찾|수집)|인터뷰|설문|수집|찾는\s*일',
    'presentation': r'발표|프레젠테이션',
    'design': r'디자인|표지|시각',
    'writing': r'원고|글.{0,4}정리|문서|대본',
}
SELF = r'(?<![가-힣])(?:저는|제가|나는|내가|전|난)(?![가-힣])|(?:저는|제가|나는|내가)(?=[가-힣])'
NPC = r'(?:한서윤|서윤)\s*(?:씨)?\s*(?:가|는|이|은)?'
NEGATIVE = re.compile(r'않|싫|거절|취소|철회|지\s*말|못(?:하|해|맡|가|갈|만나|찾)|안(?:하|해|맡|가|갈|만나)|(?<![가-힣])(?:안|못)\s')
FUTURE = re.compile(r'내일|모레|다음\s*날|[0-9]+일\s*(?:뒤|후)|수업\s*끝나고|나중에')
ACCEPT = re.compile(r'좋|그렇게|그걸로|동의|말한\s*대로|하기로|하죠|합시다|그러죠|맞아요|알겠')
DECLINE = re.compile(r'아니|싫|다른|취소|철회|거절|안\s*할|하지\s*말')
NUMBERS = {'한':1,'두':2,'세':3,'네':4,'다섯':5,'여섯':6,'일곱':7,'여덟':8,'아홉':9,'열':10,'열한':11,'열두':12}


def bound(text, quote, *, negative=False, question=False, character=False):
    if not quote or quote not in text:
        return False
    material = text
    if character:
        material = material.translate(str.maketrans('', '', '"“”‘’\''))
    from app.services.final_evidence import grounded_clause
    checked_quote=quote.translate(str.maketrans('', '', '"“”‘’\'')) if character else quote
    if not grounded_clause(material,checked_quote,negative=negative,question=question):return False
    # Check the entire enclosing clause, not just an LLM-selected positive word.
    start = text.index(quote)
    left = max(text.rfind(mark, 0, start) for mark in '.!?。！？') + 1
    ends = [text.find(mark, start + len(quote)) for mark in '.!?。！？']
    if quote[-1:] in '.!?。！？':ends.append(start+len(quote)-1)
    right = min([end for end in ends if end >= 0] or [len(text)])
    clause = text[left:right + 1]
    if not negative and NEGATIVE.search(clause):
        return False
    if not question and re.search(r'[?？]', clause):
        return False
    if re.search(r'(?:친구|동생|선배|그\s*사람|다른\s*사람)(?:가|이|는).*(?:맡|발표|조사|만나|약속|주제|회의)', clause):
        return False
    return True


def role_grounded(text, term, *, character=False):
    if re.search(r'발표할\s*때|발표\s*중|설명을?\s*(?:이어|시작|마치)',text) and not re.search(r'담당|맡|역할|분담',text):return False
    if not bound(text, term.evidence, negative=term.mode=='CANCEL',
                 question=term.mode=='PROPOSE', character=character):
        return False
    clause = term.evidence
    if re.search(r'누가|궁금|인지|무슨|무엇|뜻|알려\s*주',clause):return False
    if re.search(r'[?？]',clause) and not re.search(r'어때|어떠|어떨|하면|할까요|맡을까|담당할까|맡아|해\s*줄|해\s*주실|할래|정할',clause):return False
    if re.search('(?:'+TASKS[term.task]+r')\s*(?:말고|대신|아니)',clause):return False
    # Actor and task are independent checks. Inversion ("자료 찾는 건 제가")
    # uses the nearest subject in a task clause instead of one fixed sentence.
    inferred = role_evidence(clause, character_speaking=character)
    if inferred.get(term.actor) == term.task:
        return True
    anchors = [(m.start(), 'character' if character else 'player') for m in re.finditer(SELF, clause)]
    anchors += [(m.start(), 'player' if character else 'character') for m in re.finditer(NPC, clause)]
    anchors += [(m.start(), 'shared') for m in re.finditer(r'함께|같이|둘이|공동', clause)]
    tasks = list(re.finditer(TASKS[term.task], clause))
    for task in tasks:
        if re.match(r'\s*(?:말고|대신|아니)',clause[task.end():]):continue
        if anchors:
            closest = sorted(anchors, key=lambda item: abs(item[0]-task.start()))
            if closest[0][1] == term.actor:
                return True
    return False


def reference_offer(state, reference, text, history, bundle=None):
    if not bound(text,reference.evidence,negative=reference.intent!='ACCEPT',question=True):
        return None,'untrusted_reference'
    from app.services.final_evidence import grounded_clause
    from app.services.final_offer_evidence import named_acceptance,simple_acceptance
    discussion=state.final_story.discussion
    statuses={'PROPOSED','ACCEPTED'} if reference.intent=='CANCEL' else {'PROPOSED'}
    available=[o for o in discussion.offers if o.status in statuses]
    exact=[o for o in available if named_acceptance(state,o,text,reference.evidence,bundle)] if reference.intent=='ACCEPT' else []
    scope=grounded_clause(text,reference.evidence,negative=reference.intent!='ACCEPT',question=True)
    cue=simple_acceptance(scope or '') if reference.intent=='ACCEPT' else bool(DECLINE.search(reference.evidence))
    if not cue and not exact or reference.intent=='ACCEPT' and DECLINE.search(text):
        return None,'reference_intent_mismatch'
    subject={'roles':r'역할|분담|발표|조사','topic':r'주제','meeting':r'회의|약속|만남','movement':r'이동|출발'}
    named_kind=bool(reference.kind and re.search(subject[reference.kind],text))
    latest=[o for o in available if o.source_request_id==discussion.last_offer_request_id]
    exact_choices=[o for o in exact if (not reference.kind or o.kind==reference.kind) and (not reference.offer_id or o.offer_id==reference.offer_id)]
    named_exact=len(exact_choices)==1
    if reference.intent=='ACCEPT' and len(latest)>1 and not named_exact:
        if not(reference.kind and named_kind and len([o for o in latest if o.kind==reference.kind])==1):return None,'ambiguous_offer'
    choices=[o for o in available if not reference.kind or o.kind==reference.kind]
    if reference.offer_id:choices=[o for o in choices if o.offer_id==reference.offer_id]
    elif not (reference.intent=='CANCEL' and named_kind):choices=[o for o in choices if o.source_request_id==discussion.last_offer_request_id]
    if reference.intent=='ACCEPT' and exact and not named_exact:return None,'reference_content_mismatch'
    recent=history[-1] if history else None
    # A model-supplied ID is not evidence that the player meant an old offer.
    # Bare acceptance must refer to the proposal actually delivered most recently.
    if reference.intent=='ACCEPT' and not named_exact:
        if not recent or recent.speaker!='CHARACTER' or recent.turn_id!=discussion.last_offer_request_id:return None,'no_delivered_offer'
        choices=[o for o in choices if o.source_request_id==recent.turn_id]
    elif reference.offer_id:
        if choices and choices[0].source_request_id!=discussion.last_offer_request_id and not (named_exact or named_kind):choices=[]
    elif not (reference.intent=='CANCEL' and named_kind):
        if not recent or recent.speaker!='CHARACTER' or recent.turn_id!=discussion.last_offer_request_id:return None,'no_delivered_offer'
    return (choices[0],'referenced_offer') if len(choices)==1 else (None,'ambiguous_offer' if choices else 'no_matching_offer')


def appointment_for(state, identity=None):
    appointments = state.final_story.discussion.appointments
    if identity:
        return next((a for a in appointments if a.appointment_id==identity and a.status not in {'CANCELLED','COMPLETED'}), None)
    choices = [a for a in appointments if a.status not in {'CANCELLED','COMPLETED'}]
    return choices[-1] if len(choices)==1 else None


def relative_day(text):
    if '모레' in text:return 2
    if re.search(r'내일|다음\s*날|하루\s*(?:뒤|후)',text):return 1
    if '오늘' in text:return 0
    match = re.search(r'([0-9]{1,3})일\s*(?:뒤|후)',text)
    return int(match[1]) if match else None


def clock_minute(text):
    match = re.search(r'(오전|오후|저녁|밤)?\s*([0-9]{1,2}|열두|열한|다섯|여섯|일곱|여덟|아홉|한|두|세|네|열)\s*시(?!간)(?:\s*([0-9]{1,2})\s*분)?',text)
    if not match:return None
    hour = int(match[2]) if match[2].isdigit() else NUMBERS[match[2]]
    minute = int(match[3] or 0)
    if minute>59 or hour>23:return None
    if match[1] in {'오후','저녁','밤'} and hour<12:hour+=12
    if match[1]=='오전' and hour==12:hour=0
    return hour*60+minute


def future_place_allowed(state, bundle, target, day):
    if target not in bundle.final_policy.places:return False
    chapter = state.final_story.chapter
    if chapter in bundle.final_policy.places[target].chapters:return True
    # Only the immediate scheduled successor chapter, never arbitrary unlocking.
    active = state.story.active_event_id
    ids = [e for c in bundle.final_policy.chapters for e in c.main_events]
    if active not in ids or day is None or day<=state.final_story.day:return False
    index = ids.index(active)
    if index+1>=len(ids):return False
    rule = bundle.final_policy.events[ids[index+1]]
    return rule.chapter==chapter+1 and day>=bundle.final_policy.events[active].day and rule.chapter in bundle.final_policy.places[target].chapters


def update_appointment(state, bundle, term, text, request_id, *, character=False, accepted=False, anchor_day=None):
    if not bound(text, term.evidence, negative=term.mode=='CANCEL', question=term.mode in {'PROPOSE','AMEND'}, character=character):
        return None, 'appointment_evidence'
    if term.mode not in {'CANCEL','COMPLETE'} and re.search(r'무슨|무엇|어떤\s*뜻|뜻.{0,8}(?:뭐|무엇|궁금)|궁금|몇\s*시였|였나요|맞나요|기억',term.evidence):
        return None,'appointment_information_question'
    if '?' in term.evidence and not re.search(r'어때|어떨|어떠|괜찮|정할|정하면|만날|할까요|될까요|좋을|해\s*볼|볼까요|동의|수락',term.evidence):
        return None,'appointment_question_not_proposal'
    old = appointment_for(state, term.appointment_id)
    if term.appointment_id and old is None:return None, 'unknown_appointment'
    if not term.appointment_id and old and term.purpose and old.purpose and term.purpose!=old.purpose:
        if term.mode=='AMEND':return None,'appointment_reference_required'
        if term.mode=='PROPOSE':old=None  # Different meeting, never inherit unrelated slots or consent.
    if term.mode=='CANCEL':
        if old and DECLINE.search(text):
            old.status='CANCELLED'
            if state.final_story.discussion.active_appointment_id==old.appointment_id:
                state.final_story.discussion.active_appointment_id=None;state.final_story.discussion.scene_phase='CONVERSATION'
            return old, 'appointment_cancelled'
        return None, 'missing_cancellation'
    if term.mode=='COMPLETE':
        if old and old.status=='CONFIRMED' and old.day==state.final_story.day and old.location_id==state.scene.location_id and re.search(r'(?:회의|만남|공부|이야기).*(?:마쳤|끝났|끝냈|완료)',term.evidence):
            old.status='COMPLETED';return old,'appointment_completed'
        return None,'appointment_not_completed'
    day_offset = relative_day(term.evidence)
    anchor=state.final_story.day if anchor_day is None else anchor_day
    inherited_day=old is not None and old.day is not None and anchor+term.relative_day==old.day if term.relative_day is not None else False
    if term.relative_day is not None and day_offset!=term.relative_day and not (day_offset is None and inherited_day):return None,'relative_date_mismatch'
    minute = clock_minute(term.evidence)
    # Resolve a bare hour only against the single current appointment's agreed time band.
    if minute is not None and minute<720 and old and old.time_band in {'afternoon','evening','night'} and not re.search(r'오전|오후|저녁|밤',term.evidence):minute+=720
    inherited_minute=old is not None and term.minute==old.minute and minute is None
    if term.minute is not None and minute!=term.minute and not inherited_minute:return None,'meeting_time_mismatch'
    bands={'morning':'오전','afternoon':'오후','evening':'저녁','night':'밤'}
    if term.time_band and bands[term.time_band] not in term.evidence and minute is None and not(old and old.time_band==term.time_band):return None,'meeting_band_mismatch'
    location = next((p for p in bundle.locations if p.location_id==term.location_id),None)
    if term.location_id and (location is None or location.name not in term.evidence) and not(old and old.location_id==term.location_id):return None,'meeting_location_mismatch'
    chapter=state.final_story.chapter
    inherited=old is not None and term.purpose==old.purpose
    # The active project is server-authoritative context; an elliptical reply need
    # not repeat the word "project" every time. No model-invented purpose is accepted.
    inherited=inherited or term.purpose=='project' and chapter<=2 and state.story.active_event_id in {'event_02_team_agreement','event_03_first_project','event_04_project_crisis','event_05_presentation'}
    if term.purpose=='project' and not inherited and (chapter>2 or not re.search(r'과제|프로젝트|주제|자료|발표|회의|브랜드',text)):return None,'meeting_purpose_mismatch'
    if term.purpose=='study' and not inherited and not re.search(r'공부|시험|학습',text):return None,'meeting_purpose_mismatch'
    if term.purpose=='career' and not inherited and (chapter<4 or not re.search(r'진로|취업|회사',text)):return None,'meeting_purpose_mismatch'
    if term.purpose=='future' and not inherited and (chapter<4 or not re.search(r'미래|앞으로',text)):return None,'meeting_purpose_mismatch'
    if term.purpose=='casual' and not inherited and not re.search(r'만나|만남|놀|커피|카페|데이트',text):return None,'meeting_purpose_mismatch'
    named=[p.location_id for p in bundle.locations if p.name in term.evidence]
    updates={k:v for k,v in dict(day=anchor+day_offset if day_offset is not None else None,
        minute=minute if minute is not None else term.minute,time_band=term.time_band,
        location_id=term.location_id or (named[0] if len(named)==1 else None),purpose=term.purpose).items() if v is not None}
    if old and old.day is not None and 'day' in updates and term.mode!='AMEND':
        updates['day']=old.day
    if updates.get('day',0)>3000:return None,'meeting_date_outside_story'
    if not updates:return None,'empty_appointment'
    target=updates.get('location_id',old.location_id if old else None);day=updates.get('day',old.day if old else None)
    if target and not future_place_allowed(state,bundle,target,day):return None,'meeting_place_locked'
    discussion=state.final_story.discussion
    if old and (old.status!='CONFIRMED' or all(getattr(old,k)==v for k,v in updates.items())):appointment=old
    else:
        identity='meeting_'+hashlib.sha256((state.session_id+'|'+request_id+'|'+str(len(discussion.appointments))).encode()).hexdigest()[:20]
        appointment=Appointment(appointment_id=identity,proposer='character' if character else 'player',anchor_day=anchor)
        if old:
            for key in ['day','minute','time_band','location_id','purpose']:setattr(appointment,key,getattr(old,key))
            appointment.slot_sources=dict(old.slot_sources);appointment.revision=old.revision
            appointment.replaces_id=old.appointment_id
        discussion.appointments.append(appointment)
    changed=any(getattr(appointment,k)!=v for k,v in updates.items())
    if changed:
        appointment.revision+=1
        for key,value in updates.items():
            if getattr(appointment,key)!=value:appointment.slot_sources[key]=request_id
    for key,value in updates.items():setattr(appointment,key,value)
    owner='character' if character else 'player'
    if changed:appointment.accepted_by=[owner]
    elif owner not in appointment.accepted_by:appointment.accepted_by.append(owner)
    if accepted and 'character' not in appointment.accepted_by:appointment.accepted_by.append('character')
    if request_id not in appointment.source_requests:appointment.source_requests.append(request_id)
    confirm_appointment(appointment)
    if appointment.status=='CONFIRMED' and appointment.replaces_id:
        replaced=next((a for a in discussion.appointments if a.appointment_id==appointment.replaces_id),None)
        if replaced:replaced.status='CANCELLED'
    return appointment,'appointment_updated'


def confirm_appointment(appointment):
    complete=appointment.day is not None and (appointment.minute is not None or appointment.time_band is not None) and appointment.location_id and appointment.purpose
    appointment.status='CONFIRMED' if complete and set(appointment.accepted_by)=={'player','character'} else 'ACCEPTED' if len(appointment.accepted_by)==2 else 'PROPOSED'


def confirm_roles(state, request_id):
    plan=state.final_story.project;commitments=state.final_story.discussion.role_commitments
    if len(plan.proposed_roles)>=2 and len(set(plan.proposed_roles.values()))>=2 and set(plan.proposed_roles)<=set(commitments):
        if plan.confirmed.roles==plan.proposed_roles:
            plan.proposed_roles={};return set()
        plan.confirmed.roles=dict(plan.proposed_roles);plan.confirmed.roles_source=request_id
        plan.proposed_roles={};return {'roles'}
    return set()


def commit_delivered_role(state,reply,request_id,semantic=None,player_text=''):
    """Confirm only the NPC's own already-proposed job from a delivered pledge.

    An omitted duplicate offers.roles field must not erase an explicit pledge.
    This cannot assign the player's job or invent a new proposed assignment.
    """
    from app.services.final_project import role_evidence,FIRM
    from app.services.final_evidence import clauses,grounded_clause
    plan=state.final_story.project
    if state.final_story.chapter>2 or 'character' not in plan.proposed_roles:return set()
    for clause in clauses(reply):
        if not grounded_clause(reply,clause) or not FIRM.search(clause) or re.search(r'싶|좋겠|같|어떨',clause):continue
        roles=role_evidence(clause,character_speaking=True)
        if roles.get('character')==plan.proposed_roles['character']:
            state.final_story.discussion.role_commitments['character']=request_id
            # The model's PROPOSE/DECLARE label is not the consent source.
            # An affirmative self-assignment plus this delivered NPC pledge
            # establishes both speakers' own choices. Wishes and questions do
            # not establish the player's commitment, even if labelled DECLARE.
            for term in getattr(semantic,'roles',()):
                if term.actor!='player' or term.mode=='CANCEL' or not role_grounded(player_text,term):continue
                from app.services.final_evidence import grounded_clause
                span=grounded_clause(player_text,term.evidence)
                if span and not re.search(r'싶|희망|좋겠|편할|편하|원해',span) and plan.proposed_roles.get('player')==term.task:
                    state.final_story.discussion.role_commitments['player']=request_id
            return confirm_roles(state,request_id)
    return set()


def apply_player(state, bundle, semantic, text, request_id, reaction, history):
    plan=state.final_story.project;discussion=state.final_story.discussion;changes=set();notes=[]
    for term in semantic.roles:
        if not role_grounded(text,term):notes.append('role_evidence_mismatch');continue
        if term.mode=='CANCEL':
            if term.actor=='player':
                plan.proposed_roles.pop(term.actor,None);plan.confirmed.roles.pop(term.actor,None);discussion.role_commitments.pop(term.actor,None)
            continue
        if state.final_story.chapter>2:notes.append('project_outside_chapter');continue
        prior=plan.proposed_roles.get(term.actor,plan.confirmed.roles.get(term.actor))
        if not plan.proposed_roles and plan.confirmed.roles.get(term.actor)==term.task:
            notes.append('roles_unchanged');continue
        if prior!=term.task:discussion.role_commitments.pop(term.actor,None)
        plan.proposed_roles={**plan.confirmed.roles,**plan.proposed_roles,term.actor:term.task};plan.roles_proposal_source=request_id
        if term.actor=='player' and term.mode!='PROPOSE':discussion.role_commitments['player']=request_id
        elif term.actor=='shared' and term.mode!='PROPOSE' and reaction=='ACCEPT':discussion.role_commitments['shared']=request_id
        elif term.actor=='character' and term.mode!='PROPOSE' and reaction=='ACCEPT':discussion.role_commitments['character']=request_id
    if semantic.roles and reaction=='ACCEPT':changes|=confirm_roles(state,request_id)
    term=semantic.topic
    from app.services.final_evidence import explicit_topic_choice
    if term and state.final_story.chapter<=2 and (bound(text,term.evidence,negative=term.mode=='CANCEL',question=term.mode=='PROPOSE') or explicit_topic_choice(text,term)) and not re.search(r'무슨|무엇|뜻|궁금|인지|뭐였',term.evidence):
        if term.mode=='CANCEL':plan.proposed_topic=None;plan.confirmed.topic=None
        elif term.value and term.value in term.evidence:
            if term.value==plan.confirmed.topic:
                notes.append('topic_unchanged')
            else:plan.proposed_topic=term.value;plan.topic_proposal_source=request_id
            if reaction=='ACCEPT':
                if term.value!=plan.confirmed.topic:
                    plan.confirmed.topic=term.value;plan.confirmed.topic_source=request_id;changes.add('topic')
                plan.proposed_topic=None
    if semantic.meeting:
        _,note=update_appointment(state,bundle,semantic.meeting,text,request_id,accepted=reaction=='ACCEPT');notes.append(note)
    if semantic.reference:
        offer,note=reference_offer(state,semantic.reference,text,history,bundle=bundle);notes.append(note)
        if offer:
            if semantic.reference.intent=='ACCEPT' and (reaction=='ACCEPT' or offer.kind=='meeting' and reaction!='DECLINE'):
                offer.status='ACCEPTED'
                if offer.kind=='roles':
                    plan.proposed_roles={**plan.confirmed.roles,**plan.proposed_roles,**offer.roles}
                    for actor in offer.roles:discussion.role_commitments[actor]=request_id
                    changes|=confirm_roles(state,request_id)
                elif offer.kind=='topic':
                    if plan.confirmed.topic!=offer.topic:
                        plan.confirmed.topic=offer.topic;plan.confirmed.topic_source=request_id;changes.add('topic')
                    plan.proposed_topic=None
                elif offer.kind=='meeting':
                    appointment=appointment_for(state,offer.appointment_id)
                    if appointment:
                        if 'player' not in appointment.accepted_by:appointment.accepted_by.append('player')
                        appointment.source_requests.append(request_id);confirm_appointment(appointment)
                        if appointment.status=='CONFIRMED' and appointment.replaces_id:
                            replaced=next((a for a in discussion.appointments if a.appointment_id==appointment.replaces_id),None)
                            if replaced:replaced.status='CANCELLED'
            elif semantic.reference.intent!='ACCEPT':
                offer.status='DECLINED' if semantic.reference.intent=='DECLINE' else 'CANCELLED'
                if offer.kind=='meeting':
                    appointment=appointment_for(state,offer.appointment_id)
                    if appointment:appointment.status='CANCELLED'
                elif offer.kind=='roles':
                    for actor in offer.roles:
                        plan.proposed_roles.pop(actor,None)
                        if actor not in plan.confirmed.roles:discussion.role_commitments.pop(actor,None)
                    if semantic.reference.intent=='CANCEL':
                        plan.confirmed.roles.clear();discussion.role_commitments.clear()
                elif offer.kind=='topic':
                    plan.proposed_topic=None
                    if semantic.reference.intent=='CANCEL' and plan.confirmed.topic==offer.topic:plan.confirmed.topic=None
    return changes,notes


def semantic_movement(state,bundle,text,semantic,history):
    from app.services.final_movement import resolve_movement
    return resolve_movement(state,bundle,text,semantic,history)


def register_offers(state,bundle,semantic,reply,request_id,*,repair=False,allow_commit=True,anchor_day=None,player_text=''):
    """Called on a trial copy for the final displayed reply; no engine action replay."""
    changes=set();discussion=state.final_story.discussion;plan=state.final_story.project
    if state.story.ending_id:return changes
    from app.services.final_debug import event as trace_event
    for index,offer in enumerate(semantic.offers):
        if not bound(reply,offer.evidence,question=True,character=True):
            trace_event('offer_decision',kind_of_offer=offer.kind,approved=False,reason='untrusted_reply_clause');continue
        identity='offer_'+hashlib.sha256((state.session_id+'|'+request_id+'|'+str(index)).encode()).hexdigest()[:20]
        if any(o.offer_id==identity for o in discussion.offers):continue
        saved=SavedOffer(offer_id=identity,kind=offer.kind,source_request_id=request_id)
        if offer.kind=='roles' and state.final_story.chapter<=2:
            terms=[term for term in offer.roles if term.mode!='CANCEL' and role_grounded(reply,term,character=True)]
            if len(terms)!=len(offer.roles) or not terms:
                trace_event('offer_decision',kind_of_offer=offer.kind,approved=False,reason='role_actor_or_clause');continue
            if all(plan.confirmed.roles.get(t.actor)==t.task for t in terms):
                trace_event('offer_decision',kind_of_offer=offer.kind,approved=True,reason='unchanged_roles');continue
            saved.roles={t.actor:t.task for t in terms}
            for actor,task in saved.roles.items():
                if task!=plan.proposed_roles.get(actor,plan.confirmed.roles.get(actor)):
                    discussion.role_commitments.pop(actor,None)
            plan.proposed_roles={**plan.confirmed.roles,**plan.proposed_roles,**saved.roles};plan.roles_proposal_source=request_id
            if offer.commit and allow_commit and not repair and not re.search(r'[?？]',offer.evidence):
                for term in terms:
                    if term.actor=='character':discussion.role_commitments['character']=request_id
                # A self-role offer becomes mutual only when this delivered NPC
                # commitment fulfils the player's separately grounded request.
                offered=[t for t in semantic.roles if t.actor=='player' and t.mode!='CANCEL' and role_grounded(player_text,t) and plan.proposed_roles.get('player')==t.task]
                requested=[t for t in semantic.roles if t.actor=='character' and t.mode!='CANCEL' and role_grounded(player_text,t) and saved.roles.get('character')==t.task]
                if offered and requested and 'character' in discussion.role_commitments:
                    discussion.role_commitments['player']=request_id
                changes|=confirm_roles(state,request_id)
        elif offer.kind=='topic' and offer.topic and offer.topic not in {'그것','그걸','그 주제','어떤','무엇','새 주제','다른 주제'} and offer.topic in offer.evidence and re.search(r'주제|다루|정하|어때|어떨',offer.evidence) and state.final_story.chapter<=2:
            if offer.topic==plan.confirmed.topic:
                trace_event('offer_decision',kind_of_offer=offer.kind,approved=True,reason='unchanged_topic');continue
            saved.topic=offer.topic;plan.proposed_topic=offer.topic;plan.topic_proposal_source=request_id
        elif offer.kind=='meeting' and offer.meeting:
            appointment,reason=update_appointment(state,bundle,offer.meeting,reply,request_id,character=True,anchor_day=anchor_day)
            trace_event('appointment_decision',approved=appointment is not None,reason=reason,inherited=bool(offer.meeting.appointment_id),status=appointment.status if appointment else None)
            if not appointment:continue
            saved.appointment_id=appointment.appointment_id
        elif offer.kind=='movement' and offer.location_id:
            from app.schemas.game import PendingAction
            from app.schemas.final_state import SharedPromise
            places={p.location_id:p for p in bundle.locations};target=offer.location_id
            if target not in places or target not in places[state.scene.location_id].neighbors or state.final_story.chapter not in bundle.final_policy.places[target].chapters or bundle.final_policy.places[target].mode!='together' or state.pending_actions or places[target].name not in offer.evidence or FUTURE.search(offer.evidence):continue
            state.pending_actions.append(PendingAction(action_id=request_id,action_type='MOVE',target_id=target))
            state.final_story.promises[request_id]=SharedPromise(target_id=target,status='PROPOSED',created_day=state.final_story.day,deadline=state.final_story.day+1)
            saved.location_id=target
        else:continue
        for old in discussion.offers:
            if old.kind==saved.kind and old.status=='PROPOSED':old.status='SUPERSEDED'
        discussion.offers.append(saved);discussion.last_offer_request_id=request_id
        trace_event('offer_decision',kind_of_offer=offer.kind,approved=True,reason='delivered_offer',offer_id=saved.offer_id)
        if saved.kind=='roles' and saved.roles and all(plan.confirmed.roles.get(actor)==task for actor,task in saved.roles.items()):saved.status='ACCEPTED'
        if saved.kind=='topic' and saved.topic==plan.confirmed.topic:saved.status='ACCEPTED'
    return changes


def advance_to_meeting(state,bundle,meaning,text):
    if not meaning or not bound(text,meaning.evidence,question=meaning.intent=='CONTINUE'):return 'no_scene_advance'
    if meaning.intent=='CONTINUE':
        if not re.search(r'계속|더\s*(?:얘기|이야기|논의)',meaning.evidence):return 'scene_intent_unclear'
        state.final_story.discussion.scene_phase='CONVERSATION';return 'continue_conversation'
    if not re.search(r'내일|모레|다음|약속|만남|그때|그날|정한\s*(?:때|시간)',meaning.evidence) or not re.search(r'봅시|봐요|볼게|뵐게|봬요|만나|마무리|끝내|여기까지|넘어|이어',meaning.evidence):return 'scene_intent_unclear'
    choices=[a for a in state.final_story.discussion.appointments if a.status=='CONFIRMED' and a.day is not None and a.day>=state.final_story.day]
    if len(choices)!=1:return 'no_unique_confirmed_appointment'
    appointment=choices[0]
    meeting_text=re.sub(r'오늘은?\s*(?:여기까지|그만|이만)', '', text)
    offset=relative_day(meeting_text);minute=clock_minute(meeting_text)
    if minute is not None and minute<720 and appointment.time_band in {'afternoon','evening','night'} and not re.search(r'오전|오후|저녁|밤',text):minute+=720
    if offset is not None and state.final_story.day+offset!=appointment.day:return 'appointment_terms_changed'
    if minute is not None and appointment.minute!=minute:return 'appointment_terms_changed'
    named=[p.location_id for p in bundle.locations if p.name in text]
    if named and appointment.location_id not in named:return 'appointment_terms_changed'
    if state.story.active_event_id=='event_02_team_agreement':return 'required_agreement_unfinished'
    if state.pending_actions:return 'movement_agreement_pending'
    if not future_place_allowed(state,bundle,appointment.location_id,appointment.day):return 'appointment_place_locked'
    # Graph search validates every intermediate location. ATTEND_MEETING is an
    # explicit future scene transition; ordinary movement still requires departure.
    places={p.location_id:p for p in bundle.locations};seen={state.scene.location_id};queue=deque(seen)
    while queue:
        here=queue.popleft()
        for target in places[here].neighbors:
            if target not in seen and state.final_story.chapter in bundle.final_policy.places[target].chapters and bundle.final_policy.places[target].mode=='together':
                seen.add(target);queue.append(target)
    if appointment.location_id not in seen:return 'appointment_unreachable'
    if meaning.intent=='ATTEND_MEETING':
        if state.final_story.discussion.active_appointment_id==appointment.appointment_id and state.final_story.discussion.scene_phase=='AT_MEETING' and state.scene.location_id==appointment.location_id and state.final_story.day==appointment.day:return 'already_at_meeting'
        if set(appointment.participants)!={'player','character'} or set(appointment.accepted_by)!={'player','character'}:return 'appointment_participants_or_consent'
        if any(a.appointment_id!=appointment.appointment_id and a.status=='CONFIRMED' and a.day==appointment.day and (a.minute is None or appointment.minute is None or a.minute==appointment.minute) for a in state.final_story.discussion.appointments):return 'appointment_conflict'
        active=next((e for e in bundle.events if e.event_id==state.story.active_event_id),None)
        if active and any(state.story.event_status[k]!='COMPLETED' for k in active.prerequisites):return 'required_event_unfinished'
        if text.strip().startswith(('(','（','{')):return 'untrusted_scene_instruction'
        from app.services.final_director import advance_day
        advance_day(state,appointment.day)
        state.scene.location_id=appointment.location_id;state.final_story.remote=False
        state.scene.revision+=1
        discussion=state.final_story.discussion;discussion.scene_phase='AT_MEETING';discussion.active_appointment_id=appointment.appointment_id
        state.final_story.last_scene_version=state.state_version
        return 'attended_meeting'
    from app.services.final_director import advance_day
    advance_day(state,appointment.day)
    discussion=state.final_story.discussion;discussion.scene_phase='AT_MEETING' if appointment.location_id==state.scene.location_id else 'TRAVEL';discussion.active_appointment_id=appointment.appointment_id
    return 'next_meeting_ready'


def context(state):
    f=state.final_story;d=f.discussion
    appointments=[]
    for a in [a for a in d.appointments if a.status not in {'CANCELLED','COMPLETED'}][-8:]:
        item=a.model_dump();item['source_requests']=item['source_requests'][-3:]
        delta=a.day-f.day if a.day is not None else None
        item['relative_day']=delta;item['date_label']='오늘' if delta==0 else '내일' if delta==1 else '모레' if delta==2 else (f'이야기 {a.day}일째' if a.day is not None else '미정')
        appointments.append(item)
    return dict(game_day=f.day,roles=f.project.confirmed.roles,topic=f.project.confirmed.topic,
        offers=[o.model_dump() for o in d.offers if o.status=='PROPOSED'][-4:],
        appointments=appointments,scene_phase=d.scene_phase)


def meeting_guidance(state,bundle):
    discussion=state.final_story.discussion
    appointment=appointment_for(state,discussion.active_appointment_id)
    if not appointment:return None
    places={p.location_id:p for p in bundle.locations};target=appointment.location_id
    if target==state.scene.location_id:
        return f'약속한 장소인 {places[target].name}에서 이야기를 이어가요.'
    seen={state.scene.location_id};queue=deque([(state.scene.location_id,None)])
    while queue:
        here,first=queue.popleft()
        if here==target:
            current=places[state.scene.location_id].name
            if first==target:return f'약속한 날이 되었어요. 지금 {current}에 있으니 {places[target].name}까지 함께 갈지 먼저 정해요.'
            return f'약속한 날이 되었어요. 다음 경유지는 {places[first].name}, 약속 장소는 {places[target].name}이에요. 함께 이동할지 먼저 정해요.'
        for neighbor in places[here].neighbors:
            if neighbor not in seen and state.final_story.chapter in bundle.final_policy.places[neighbor].chapters:
                seen.add(neighbor);queue.append((neighbor,first or neighbor))
    return '약속 장소까지 갈 수 있는 경로를 아직 확인하지 못했어요. 지금 있는 곳에서 먼저 이야기해요.'
