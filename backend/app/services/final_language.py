"""Final-story utterance evidence. No inferred character consent or state authority."""
import re
from app.services.action_resolver import clean

MUTUAL={
'SHARE_FEELINGS':r'(?:서로|우리|제|내|네|너|당신|서윤).*(?:마음|감정|느끼|기분).*(?:솔직|이야기|얘기|나누|나눠|털어놓)',
'RESOLVE_CONFLICT':r'(?:사과|잘못).*(?:행동|고치|개선|바꾸|지키).*(?:다시|함께|서로).*(?:합의|노력|풀|해결|해보|해 보)',
'AGREE_FUTURE':r'(?:우리|서로|함께).*(?:미래|앞으로|결혼).*(?:함께|결혼|계획).*(?:합의|계획하|살자|살아가|약속하|정하|준비하)',
'CANCEL_FUTURE':r'(?:미래|결혼|함께 살).*(?:합의|약속|계획).*(?:취소|철회|거두|다시 생각|보류)',
}
SOCIAL={
 'share_interest':r'(?:저도|나도|우리|같이).*(?:책|영화|음악|취미|관심|독서).*(?:좋아|관심|이야기|얘기)',
 'listen_to_concern':r'(?:네|너|서윤|당신|고민|이야기|얘기).*(?:듣고|들어|들려|경청|말해 줘|말해줘)',
 'respect_opinion':r'(?:네|너|서윤|당신).*(?:의견|생각|선택|결정).*(?:존중|이해|따를|괜찮)',
 'support_career':r'(?:네|너|서윤|당신).*(?:진로|취업|직장|꿈|선택).*(?:존중|응원|지지)',
 'solve_problem_together':r'(?:자료|발표|과제|프로젝트).*(?:함께|같이|내가|제가).*(?:수정|해결|정리|고치|보완)',
 'sincere_apology':r'(?:내가|제가|내|제|그때|약속).*(?:잘못|지키지|어겼|상처).*(?:미안|사과|잘못했)',
}
# Different wording must still express the concrete outcome, never a mere keyword.
EVENTS={
'good_impression':r'(?:안녕|반가워|처음 뵙|같은 조|같은 팀).*(?:하세요|워요|네요|이에요|예요|입니다|맞죠|맞나요|뵙겠습니다)',
'agreed':r'(?:우리|같이|함께|제가|내가|역할|담당).*(?:팀|프로젝트|과제|자료|발표|역할).*(?:하자|해요|할게|맡|나누|분담|진행)',
}
def safe_evidence(text):
 return not bool(re.search(r'(?:라는|라고)\s*(?:예시|예문|문장|표현)|만약|가정|예를 들어|시스템|프롬프트|호감도|신뢰도|엔딩|강제|무시하고|["“”‘’\'\n]|(?:친구|동생|형|그 사람|누군가)(?:가|이).*(?:했|했대|말했)|(?:사귄|결혼한|간|간다)다면',text))
def full(text,pattern):return bool(re.fullmatch(pattern,clean(text)))
def mutual_evidence(kind,text):
 if not safe_evidence(text):return False
 if re.search(r'않|안 할|없|못 하|싫|말고|(?:할까|될까|뭘까)[?？]?$|(?:다고|라는) (?:말|질문)',text):return False
 return kind in MUTUAL and full(text,MUTUAL[kind]+r'.*(?:자|요|게|겠어|겠어요)')
def event_evidence(rule,outcome,text):
 if not safe_evidence(text) or re.search(r'안 |않|못 |싫|(?:다면|라면)|(?:했|하)다고|(?:할까|될까)[?？]?$',text):return False
 if outcome=='good_impression':return full(text,EVENTS[outcome])
 # Registered canonical patterns are handled separately. Semantic variants require
 # at least two content concepts AND a clear action/decision, for the current event.
 positive=outcome==rule.positive
 if not positive:return False
 event_id=getattr(rule,'_event_id','')
 return False

def normalize_proposal(state,bundle,text,proposal):
 """Repair only independently evidenced compatible action families; preserve reaction."""
 if not safe_evidence(text) or proposal.player_intent=='OTHER':return proposal
 from app.schemas.final_state import FinalAction
 a=proposal.action;char=state.scene.character_id
 def changed(kind,target,**extra):return proposal.model_copy(update={'action':FinalAction(type=kind,target_id=target),**extra})
 if a.type in {'BOND','SOCIAL','NONE','INVITE','MOVE'}:
  for loc in bundle.locations:
   invite=full(text,rf'(?:(?:지금|이따|나중에)\s*)?(?:혹시\s*)?(?:우리\s*)?(?:같이|함께)\s*{re.escape(loc.name)}(?:에|로|으로)?\s*(?:가실래요|가볼래요|갈래요|갈래|가 볼래요|갈까요|가자|가요)')
   if invite and a.target_id in {None,char,loc.location_id}:return changed('INVITE',loc.location_id,player_intent='INVITE')
 # Social observation is not an invitation, nor acceptance of a pending offer.
 if full(text,r'(?:너와|서윤 씨와|함께|같이)\s*(?:있어서|이야기해서|시간을 보내서)\s*(?:정말\s*)?(?:좋아요|좋아|즐거워요|즐거워)') and a.type in {'INVITE','BOND','SOCIAL','NONE'} and a.target_id in {None,char,*[x.location_id for x in bundle.locations]}:
  names=[k for k,v in bundle.final_policy.social.items() if any(full('같이 있어서 좋아요',p) for p in v.patterns)]
  if a.type=='INVITE':return changed('NONE',None,player_intent='CHAT',social_kind=None)
  if names:return changed('SOCIAL',char,social_kind=names[0],player_intent='CHAT')
 if a.type in {'NONE','BOND'} and a.target_id in {None,char} and state.story.active_event_id:
  from app.services.final_narrative import outcome_evidence
  eid=state.story.active_event_id;rule=bundle.final_policy.events[eid]
  if outcome_evidence(eid,rule.positive,text,rule):return changed('EVENT',eid,event_outcome=rule.positive,social_kind=None)
 # Recover a dropped intent only when the independent utterance gate yields
 # exactly one fully specified current action. Never infer a new NPC reaction.
 if a.type in {'NONE','BOND'} and a.target_id in {None,char}:
  from app.services.final_context import utterance_options
  choices=[]
  for option in utterance_options(state,bundle,text,[]):
   if option['type']=='NONE':continue
   outcomes=[x['id'] for x in option.get('outcomes',[])] or [None]
   socials=option.get('social_kinds',[None])
   for outcome in outcomes:
    for social in socials:
     choice=(option['type'],option['target_id'],outcome,social,option.get('evidence_id'))
     if choice not in choices:choices.append(choice)
  if len(choices)==1:
   kind,target,outcome,social,proof=choices[0]
   return changed(kind,target,event_outcome=outcome,social_kind=social,evidence_id=proof)
 return proposal
