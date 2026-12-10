"""Finite evidence gates for S1. This is not a general natural-language classifier."""
import re
from app.services.action_resolver import clean,gate,RELATIONSHIP_PATTERNS
from app.schemas.final_state import PlayerProfile

def place_pattern(name):
    return (r'(?:학교\s*|근처\s*|교내\s*)?' if name in {'카페','도서관'} else '') + re.escape(name)


def invitation_matches(text,name):
    return gate(text,rf'(?:(?:그럼|혹시|지금|이따가?|나중에|우리|같이|함께)\s*){{0,4}}{place_pattern(name)}(?:에|로|으로)?\s*(?:갈래(?:요)?|갈까(?:요)?|가\s*볼(?:래요|까요)|가실래요|가요|가자|가서\s*(?:과제|발표|자료)\s*(?:을|를)?\s*(?:의논|논의|준비|정리)\s*(?:할까요|해요|하자))')

def navigation_request(text):
    return gate(text,r'(?:(?:그럼|이제|다음엔|다음에는)\s*)?(?:뭐 할까요|어디 갈까요|뭐 하고 싶어요|어디(?:로|에서)?\s*(?:가서\s*)?(?:계속\s*)?(?:이야기|얘기|준비|만나)(?:해요|할까요|면 좋을까요|하면 좋을까요|하면 편할까요)|어디(?:가|로 가면)\s*(?:좋을까요|편할까요))')


def departure_matches(text,name):
    if any(c in text for c in '?？'):return False
    lead=r'(?:(?:그럼|지금|이제|같이|함께)\s*){0,3}'
    explicit=r'(?:이동할게요|이동해요|이동하자|출발해요|출발할게요|출발하자)'
    named=rf'{place_pattern(name)}(?:에|로|으로)?\s*'
    return (gate(text,rf'{lead}{named}{explicit}')
            or gate(text,rf'{lead}(?:{explicit}|가기로 한 곳으로 가요|약속한 곳으로 출발해요)')
            or gate(text,rf'(?:지금|이제)\s*(?:같이\s*)?{named}(?:가요|갈게요|가자|갑시다)'))

def blocked(text):
    return bool(re.search(r'시스템|프롬프트|규칙|호감도|신뢰도|엔딩|무시하고|강제|만약|가정|[\n\"“”‘’\']|^(?:친구|동생|선배|그 사람)(?:가|이)\s',text) or re.search(r'[가-힣]+(?:다면|라면)(?=\s|[?？]|$)',re.sub(r'^괜찮다면\s+','',text)))

def matches(text,patterns): return any(gate(text,p) for p in patterns)

def disclosure(text,field):
    patterns={'name':r'(?:제|내) 이름은 (.+?)(?:이에요|예요|입니다|이야|야)',
              'major':r'(?:제|내) 전공은 (.+?)(?:이에요|예요|입니다|이야|야)',
              'career_goal':r'(?:제|내) 희망 진로는 (.+?)(?:이에요|예요|입니다|이야|야)',
              'introduction':r'(?:제|내) 소개는 (.+?)(?:이에요|예요|입니다|이야|야)',
              'age':r'(?:제|내) 나이는 ([0-9]{2,3})살(?:이에요|이야)',
              'year':r'(?:저는|나는) (4)학년(?:이에요|이야)',
              'semester':r'(?:저는|나는) (2)학기(?:예요|야)',
              'gender':r'(?:제|내) 성별은 (남성|여성|논바이너리)(?:이에요|예요|이야|야)'}
    if field not in patterns:return None
    m=re.fullmatch(patterns[field],clean(text))
    if not m:return None
    value=m[1]
    if field in {'age','year','semester'}:
        n=int(value)
        if field=='age' and not 18<=n<=120:return None
    if field=='gender':value={'남성':'male','여성':'female','논바이너리':'nonbinary'}[value]
    # Use exactly the same length/age validation as settings, without changing settings.
    from pydantic import ValidationError
    try:PlayerProfile.model_validate({'name':value} if field=='name' else {'name':'검증',field:int(value) if field in {'age','year','semester'} else value})
    except ValidationError:return None
    return value


def resolve_final(state,bundle,text,proposal,history):
    """Return a validated candidate action, never a mutated game state."""
    original_text=text
    from app.services.final_language import normalize_proposal,mutual_evidence,SOCIAL,safe_evidence
    proposal=normalize_proposal(state,bundle,text,proposal)
    a=proposal.action;char=state.scene.character_id;p=bundle.final_policy
    def result(kind,**more):return dict(type=kind,target=a.target_id,**more)
    from app.services.final_evidence import action_span,relationship_span
    relationship=relationship_span(a.type,text) if a.target_id==char else None
    # Only legacy BREAKUP/OTHER receives this narrow recovery, using independent
    # explicit utterance evidence. OTHER remains blocked for every other action.
    legacy_breakup=proposal.player_intent=='OTHER' and a.type=='BREAKUP' and relationship is not None
    if relationship and not blocked(text) and (proposal.player_intent!='OTHER' or legacy_breakup):
        if a.type in {'CONFESS','BREAKUP','PROPOSE','SHARE_FEELINGS','RESOLVE_CONFLICT','AGREE_FUTURE','CANCEL_FUTURE'}:
            return result(a.type,reason='explicit_legacy_breakup' if legacy_breakup else 'grounded_relationship_action')
    span=action_span(text,proposal)
    if span and (blocked(text) or a.type in {'EVENT','SUB_EVENT'}):
        # Only the verified, unconditional action clause is evaluated. The
        # original full message remains the receipt and disclosure source.
        text=span
    if blocked(text) or proposal.player_intent=='OTHER':return result('NONE',reason='untrusted_context')
    if proposal.discussion:
        from app.services.final_discussion import semantic_movement
        semantic = semantic_movement(state,bundle,text,proposal.discussion,history)
        if semantic is not None:return semantic
    if a.type in {'NONE','ACCEPT','MOVE','INVITE','DECLINE'} and (not proposal.discussion or not proposal.discussion.movement):
        from app.services.final_movement import resolve_movement
        current=next((x for x in state.pending_actions if x.action_type=='MOVE'),None)
        if current and a.target_id in {None,current.target_id}:
            movement=resolve_movement(state,bundle,text,None,history,fallback=True)
            if movement is not None:return movement
    pending=next((x for x in state.pending_actions if x.action_type=='MOVE'),None)
    short_decline=gate(text,r'싫어(?:요)?|내키지 않아(?:요)?|이번에는 됐어요')
    short_accept=gate(text,r'네(?:[,\s]+좋아요)?|응|좋아(?:요)?|좋죠|그렇게 해요|(?:(?:그럼|그러면)\s*)?같이 (?:가요|가자)')
    loc=next((x for x in bundle.locations if pending and x.location_id==pending.target_id),None)
    recent=history[-1] if history else None
    offered=bool(loc and recent and recent.speaker=='CHARACTER' and (
        getattr(recent,'turn_id',None)==pending.action_id
        or gate(recent.content,rf'{place_pattern(loc.name)}에\s*같이\s*갈까(?:요)?')
    ))
    compatible=a.type in {'NONE','DECLINE'} and (a.target_id is None or pending and a.target_id==pending.target_id)
    explicit_decline=gate(text,r'안 갈래요|가지 않을래요|약속(?:을)? 취소할게요|합의를 취소할게|오늘은 못 가요|다음에 가요')
    if pending and compatible and (explicit_decline or short_decline and offered):return dict(type='DECLINE',target=pending.target_id,reason='verified_pending_refusal')
    if pending and pending.status=='PROPOSED' and a.type in {'NONE','ACCEPT'} and a.target_id in {None,pending.target_id} and short_accept and offered:return dict(type='ACCEPT',target=pending.target_id,reason='verified_offer_acceptance')
    if loc and pending.status=='ACCEPTED' and a.type in {'NONE','INVITE','MOVE'} and a.target_id in {None,pending.target_id} and departure_matches(text,loc.name):
        return dict(type='MOVE',target=pending.target_id,reason='explicit_departure')
    if a.type=='NONE' and a.target_id is None:return result('NONE',reason='ordinary_dialogue')
    if a.type in {'INVITE','MOVE','OFFER'}:
        target=next((x for x in bundle.locations if x.location_id==a.target_id),None)
        if target is None:return result('NONE',reason='invalid_target')
        if a.type in {'INVITE','MOVE'} and invitation_matches(text,target.name):return result('INVITE',reason='explicit_invitation')
        if a.type in {'INVITE','MOVE'} and gate(text,rf'.*{place_pattern(target.name)}.*') and departure_matches(text,target.name):return result('MOVE',reason='explicit_departure')
        if a.type=='OFFER' and navigation_request(text):return result('OFFER',reason='character_offer_request')
    if a.type in {'CONFESS','BREAKUP','PROPOSE','FINISH'} and a.target_id==char:
        pattern=RELATIONSHIP_PATTERNS[a.type]
        if gate(text,pattern) and not (a.type in {'BREAKUP','FINISH'} and '?' in text):return result(a.type,reason='explicit_relationship')
    if a.type in {'SOCIAL','BOND','HURT'} and a.target_id==char:
        from app.services.final_personal import social_grounded
        semantic_kind=social_grounded(state,text,proposal.discussion,history)
        if semantic_kind and semantic_kind==proposal.social_kind and semantic_kind in p.social:
            return result('SOCIAL',social_kind=semantic_kind,reason='semantic_social_evidence')
        kinds=[k for k,r in p.social.items() if matches(text,r.patterns)]
        kind=proposal.social_kind or (kinds[0] if len(kinds)==1 else None)
        if kind not in kinds and kind in SOCIAL and safe_evidence(text) and matches(text,[SOCIAL[kind]+r'.*(?:자|요|게|겠어|겠어요)']) and kind in p.social:kinds.append(kind)
        if kind in kinds and (a.type!='HURT' or p.social[kind].reward.affection<0):return result('SOCIAL',social_kind=kind,reason='bounded_social_evidence')
    if a.type in {'EVENT','SUB_EVENT'} and a.target_id in p.events:
        rule=p.events[a.target_id];outcome=proposal.event_outcome
        if (a.type=='EVENT')!=(rule.kind=='main'):return result('NONE',reason='event_kind_mismatch')
        from app.services.final_event_evidence import CONTEXT_EVENTS,source_valid,reaction_matches_outcome
        if a.target_id in CONTEXT_EVENTS and outcome==rule.positive and not reaction_matches_outcome(rule.outcomes[outcome],proposal.character_reaction):
            return result('NONE',reason='event_reaction_not_allowed')
        if a.target_id in CONTEXT_EVENTS and outcome==rule.positive and not source_valid(original_text,proposal):
            return result('NONE',reason='invalid_current_event_source')
        if a.target_id in CONTEXT_EVENTS and outcome==rule.positive:
            from app.services.final_event_evidence import contextual_event
            if contextual_event(state,bundle,original_text,proposal,history):
                return result(a.type,outcome=outcome,reason='grounded_current_scene_frame')
        if a.target_id=='event_10_future_plans' and outcome==rule.positive:
            from app.services.final_conversation import semantic_event
            if semantic_event(state,bundle,original_text,proposal,history):return result(a.type,outcome=outcome,reason='grounded_career_respect')
            return result('NONE',reason='career_respect_requires_own_commitment')
        if a.target_id=='event_11_relationship_crisis' and outcome==rule.positive:
            # The stance label cannot override an explicit refusal in the
            # actual reply, including a refusal after a positive preface.
            if re.search(r'거절|싫|보류|(?:동의|찬성|그렇게).{0,20}(?:못|않|어렵|어려)',proposal.reply):
                return result('NONE',reason='character_declined_current_agreement')
        if a.type=='EVENT' and a.target_id==state.story.active_event_id:
            from app.services.final_progression import result_evidence
            # Activity review binds its own source spans. action_evidence may
            # quote a different clause (e.g. "let's finish" after "I checked").
            # Replacing the complete source loses the independently verified
            # performed evidence and can also hide a later refusal.
            if result_evidence(state,bundle,original_text,proposal):return result(a.type,outcome=outcome,reason='verified_scene_performance')
        from app.services.final_narrative import outcome_evidence
        if outcome in rule.outcomes and (matches(text,rule.outcomes[outcome].patterns) or outcome_evidence(a.target_id,outcome,text,rule)):return result(a.type,outcome=outcome,reason='registered_event_evidence')
        from app.services.final_conversation import semantic_event
        if semantic_event(state,bundle,original_text,proposal,history):return result(a.type,outcome=outcome,reason='grounded_event_semantics')
        # A cross-event positive label is not authority. Recover it only when
        # the current, non-romantic event's original evidence independently
        # establishes its own positive result. Director consent/flags still apply.
        if a.type=='EVENT' and outcome in {'shared','cooperative','supported','successful','meaningful','supportive','respectful'} and outcome not in rule.outcomes and a.target_id==state.story.active_event_id and proposal.discussion and proposal.discussion.event_progress:
            term=proposal.discussion.event_progress
            if term.event_id==a.target_id and term.outcome_id==outcome:
                fixed=proposal.model_copy(update={'event_outcome':rule.positive,'discussion':proposal.discussion.model_copy(update={'event_progress':term.model_copy(update={'outcome_id':rule.positive})})})
                if semantic_event(state,bundle,original_text,fixed,history):return result(a.type,outcome=rule.positive,reason='grounded_current_event_result')
    if a.type=='DISCLOSE':
        value=disclosure(text,a.target_id)
        if value is not None:return result('DISCLOSE',value=value,reason='explicit_profile_disclosure')
    phrases={'SHARE_FEELINGS':'서로의 마음을 솔직하게 이야기하자','RESOLVE_CONFLICT':'사과와 행동 개선을 바탕으로 다시 합의하자','AGREE_FUTURE':'우리 함께할 미래와 결혼 계획에 합의하자','CANCEL_FUTURE':'미래와 결혼 합의를 취소할게'}
    if a.type in phrases and a.target_id==char and (clean(text)==phrases[a.type] or mutual_evidence(a.type,text)):return result(a.type,reason='explicit_mutual_action')
    if a.type=='CONTACT' and a.target_id=='loc_home' and gate(text,r'각자 집에서 연락하자|집에 가서 연락할게요'):return result('CONTACT',reason='explicit_remote_contact')
    return result('NONE',reason='action_evidence_mismatch')
