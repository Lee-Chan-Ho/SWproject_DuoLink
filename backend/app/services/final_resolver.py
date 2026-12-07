"""Finite evidence gates for S1. This is not a general natural-language classifier."""
import re
from app.services.action_resolver import clean,gate,invite_pattern,departure_matches,RELATIONSHIP_PATTERNS
from app.schemas.final_state import PlayerProfile



def departure_matches(text,name):
    if any(c in text for c in '?？'):return False
    return gate(text,rf'(?:(?:지금|이제)\s*)?(?:(?:같이|함께)\s*)?{re.escape(name)}(?:에|로|으로)?\s*(?:이동할게요|이동해요|이동하자|가요|갈게요|가자|갑시다|출발해요|출발할게요|출발하자)')

def blocked(text):
    return bool(re.search(r'시스템|프롬프트|규칙|호감도|신뢰도|엔딩|무시하고|강제|만약|가정|[\n\"“”‘’\']',text) or re.search(r'[가-힣]+(?:다면|라면)(?=\s|[?？]|$)',re.sub(r'^괜찮다면\s+','',text)))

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
    from app.services.final_language import normalize_proposal,mutual_evidence,SOCIAL,safe_evidence
    proposal=normalize_proposal(state,bundle,text,proposal)
    a=proposal.action;char=state.scene.character_id;p=bundle.final_policy
    def result(kind,**more):return dict(type=kind,target=a.target_id,**more)
    if blocked(text) or proposal.player_intent=='OTHER':return result('NONE',reason='untrusted_context')
    pending=next((x for x in state.pending_actions if x.action_type=='MOVE'),None)
    short_decline=gate(text,r'싫어(?:요)?|내키지 않아(?:요)?')
    short_accept=gate(text,r'네|응|좋아(?:요)?|같이 가요|같이 가자')
    loc=next((x for x in bundle.locations if pending and x.location_id==pending.target_id),None)
    recent=history[-1] if history else None
    offered=bool(loc and recent and recent.speaker=='CHARACTER' and (getattr(recent,'turn_id',None)==pending.action_id or loc.name in recent.content and re.search(r'갈까|가자|가요|약속|가기로',recent.content)))
    compatible=a.type in {'NONE','DECLINE'} and (a.target_id is None or pending and a.target_id==pending.target_id)
    explicit_decline=gate(text,r'안 갈래요|가지 않을래요|약속 취소할게요|합의를 취소할게|오늘은 못 가요|다음에 가요')
    if pending and compatible and (explicit_decline or short_decline and offered):return dict(type='DECLINE',target=pending.target_id,reason='verified_pending_refusal')
    if pending and pending.status=='PROPOSED' and a.type in {'NONE','ACCEPT'} and a.target_id in {None,pending.target_id} and short_accept and offered:return dict(type='ACCEPT',target=pending.target_id,reason='verified_offer_acceptance')
    if a.type=='NONE' and a.target_id is None:return result('NONE',reason='ordinary_dialogue')
    if a.type in {'INVITE','MOVE','OFFER'}:
        target=next((x for x in bundle.locations if x.location_id==a.target_id),None)
        if target is None:return result('NONE',reason='invalid_target')
        if a.type in {'INVITE','MOVE'} and gate(text,invite_pattern(target.name)):return result('INVITE',reason='explicit_invitation')
        if a.type in {'INVITE','MOVE'} and departure_matches(text,target.name):return result('MOVE',reason='explicit_departure')
        if a.type=='OFFER' and gate(text,r'뭐 할까요|어디 갈까요|뭐 하고 싶어요'):return result('OFFER',reason='character_offer_request')
    if a.type in {'CONFESS','BREAKUP','PROPOSE','FINISH'} and a.target_id==char:
        pattern=RELATIONSHIP_PATTERNS[a.type]
        if gate(text,pattern) and not (a.type in {'BREAKUP','FINISH'} and '?' in text):return result(a.type,reason='explicit_relationship')
    if a.type in {'SOCIAL','BOND','HURT'} and a.target_id==char:
        kinds=[k for k,r in p.social.items() if matches(text,r.patterns)]
        kind=proposal.social_kind or (kinds[0] if len(kinds)==1 else None)
        if kind not in kinds and kind in SOCIAL and safe_evidence(text) and matches(text,[SOCIAL[kind]+r'.*(?:자|요|게|겠어|겠어요)']) and kind in p.social:kinds.append(kind)
        if kind in kinds and (a.type!='HURT' or p.social[kind].reward.affection<0):return result('SOCIAL',social_kind=kind,reason='bounded_social_evidence')
    if a.type in {'EVENT','SUB_EVENT'} and a.target_id in p.events:
        rule=p.events[a.target_id];outcome=proposal.event_outcome
        if (a.type=='EVENT')!=(rule.kind=='main'):return result('NONE',reason='event_kind_mismatch')
        from app.services.final_narrative import outcome_evidence
        if outcome in rule.outcomes and (matches(text,rule.outcomes[outcome].patterns) or outcome_evidence(a.target_id,outcome,text,rule)):return result(a.type,outcome=outcome,reason='registered_event_evidence')
    if a.type=='DISCLOSE':
        value=disclosure(text,a.target_id)
        if value is not None:return result('DISCLOSE',value=value,reason='explicit_profile_disclosure')
    phrases={'SHARE_FEELINGS':'서로의 마음을 솔직하게 이야기하자','RESOLVE_CONFLICT':'사과와 행동 개선을 바탕으로 다시 합의하자','AGREE_FUTURE':'우리 함께할 미래와 결혼 계획에 합의하자','CANCEL_FUTURE':'미래와 결혼 합의를 취소할게'}
    if a.type in phrases and a.target_id==char and (clean(text)==phrases[a.type] or mutual_evidence(a.type,text)):return result(a.type,reason='explicit_mutual_action')
    if a.type=='CONTACT' and a.target_id=='loc_home' and gate(text,r'각자 집에서 연락하자|집에 가서 연락할게요'):return result('CONTACT',reason='explicit_remote_contact')
    return result('NONE',reason='action_evidence_mismatch')
