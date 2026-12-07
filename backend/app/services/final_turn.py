"""Final-story live processor: one approved state transition, at most one dialogue repair."""
import json,logging,re,time
from pydantic import ValidationError
from app.schemas.final_state import FinalProposal
from app.schemas.game import ChatMessage
from app.services.story_turn import StoryTurnProcessor
from app.services.final_director import FinalDirector
from app.services.final_context import build_messages,constrained_proposal
from app.services.final_memory import story_recall,recall_action_parts,memory_records
from app.services.final_language import normalize_proposal
from app.services.ollama_provider import OllamaProvider,StoryAIInvalidResponse,StoryAIUnavailable,StoryAIContextTooLarge
from app.services.game_director import safe_korean
from app.services.dialogue_quality import repeats_recent,speaker_issue,style_issue,adjust_style
logger=logging.getLogger(__name__)

def dialogue_valid(reply,state,diagnostic,canonical,history,latest=''):
 if speaker_issue(reply,'한서윤',state.final_story.known_profile.get('name')):return False
 if re.search(r'친구가.*(?:나한테|내게|저에게)',latest) and re.search(r'저도 그|나한테도|저한테도|네가 나를|네가 저한테',reply):return False
 if not any(p.accepted and p.status in {'ACCEPTED','FULFILLED'} for p in state.final_story.promises.values()) and re.search(r'카페|도서관|오후|오전|요일',reply) and re.search(r'기다릴게|자리 잡고|약속했|보기로 했|만나기로 했',reply):return False
 if not safe_korean(reply) or re.search(r'\{|\}|system|assistant|프롬프트|호감도|신뢰도|event_|loc_|character_|<|>',reply,re.I):return False
 if repeats_recent(reply,history):return False
 kind=diagnostic['action'];approved=diagnostic['approved']
 if kind in {'CONFESS','PROPOSE'}:
  actual=state.relationships[state.scene.character_id].status
  says_yes=bool(re.search(r'사귀자|사귀어|결혼하자|결혼해|나도 좋아',reply))
  if says_yes and not(approved and actual in {'DATING','ENGAGED'}):return False
  if approved and actual in {'DATING','ENGAGED'} and re.search(r'싫|거절|안 돼|못 하|아직은',reply):return False
 if kind in {'INVITE','ACCEPT','OFFER'} and re.search(r'도착|왔네|와 있|이동했',reply):return False
 if kind=='MOVE' and approved and re.search(r'가면|출발할까|이동할까|갈까요',reply):return False
 if kind=='MOVE' and not approved and re.search(r'도착|이동했|왔네',reply):return False
 if not approved and re.search(r'사귀자|결혼하자|합의했|졸업했|약속했|해결됐|발표를 마쳤',reply):return False
 if kind=='NONE' and re.search(r'우리 (?:사귀|결혼|헤어)|도착했|약속했|합의했',reply):return False
 if diagnostic.get('reason')=='untrusted_context' and re.search(r'네가 멍청|네가 나한테|너한테 모욕',reply):return False
 if approved and kind in {'EVENT','SUB_EVENT','MOVE','CONFESS','PROPOSE','AGREE_FUTURE'} and reply in {'조금 더 이야기해요.','조금 더 이야기해 볼까요?'}:return False
 return True

class FinalTurnProcessor(StoryTurnProcessor):
 def process(self,state,request,bundle,history,memories):
  parts=recall_action_parts(request.message)
  recalls=[story_recall(state,text,memories,bundle) for text in parts]
  non_recall=[text for text,answer in zip(parts,recalls) if answer is None]
  recalled=[answer for answer in recalls if answer is not None]
  if recalled and not non_recall:
   conserved=state.model_copy(deep=True,update={'state_version':state.state_version+1})
   logger.info('final turn direct_recall=true calls=0')
   return conserved,ChatMessage(speaker='CHARACTER',character_id=state.scene.character_id,content=' '.join(recalled)),[]
  if recalled and len(non_recall)==1:
   # Keep the full wire request/ID in the API receipt and LOG. Only send the
   # action clause to the existing Story AI and Director authorization path.
   request=request.model_copy(update={'message':non_recall[0]})
  else:
   recalled=[]
  prompt=build_messages(state,bundle,request.message,history,memories,getattr(self.provider,'context',4096))
  response_model=constrained_proposal(prompt) if isinstance(self.provider,OllamaProvider) else FinalProposal
  start=time.monotonic();raw=self.provider.generate(prompt,response_model=response_model)
  try:proposal=FinalProposal.model_validate(raw.model_dump() if hasattr(raw,'model_dump') else raw)
  except ValidationError as exc:raise StoryAIInvalidResponse('invalid final proposal') from exc
  proposal=normalize_proposal(state,bundle,request.message,proposal)
  calls=1;live=isinstance(self.provider,OllamaProvider) or getattr(self.provider,'allow_dialogue_repair',False)
  # One bounded reclassification is reserved for a clearly evidenced current
  # event mislabelled as movement. Do not replace consent or execute a draft.
  from app.services.final_narrative import outcome_evidence
  from app.services.final_resolver import resolve_final
  eid=state.story.active_event_id
  if live and eid and proposal.action.type in {'MOVE','INVITE'} and outcome_evidence(eid,bundle.final_policy.events[eid].positive,request.message,bundle.final_policy.events[eid]) and resolve_final(state,bundle,request.message,proposal,history)['type']=='NONE':
   data=json.loads(prompt[1]['content']);data['history']=[];data['task']='최신 발화는 장소 이동이 아니라 현재 과제/사건에 대한 실제 행동이다. 현재 사건의 근거와 결과를 재분류한다. 미래 사건이나 동의를 창작하지 않는다.'
   again=[prompt[0],{'role':'user','content':json.dumps(data,ensure_ascii=False,separators=(',',':'))}]
   calls+=1
   try:
    corrected=self.provider.generate(again,response_model=FinalProposal);corrected=FinalProposal.model_validate(corrected.model_dump() if hasattr(corrected,'model_dump') else corrected)
    if corrected.action.type=='EVENT' and corrected.action.target_id==eid:
     corrected=corrected.model_copy(update={'character_reaction':proposal.character_reaction})
     proposal=normalize_proposal(state,bundle,request.message,corrected)
   except (StoryAIInvalidResponse,StoryAIUnavailable,StoryAIContextTooLarge,ValidationError):pass
  diagnostic={};approved,canonical=FinalDirector().apply(state,request,bundle,proposal,history=history,diagnostics=diagnostic)
  style=next(c.speech_style[approved.relationships[approved.scene.character_id].status] for c in bundle.characters if c.character_id==approved.scene.character_id)
  proposal=proposal.model_copy(update={'reply':adjust_style(proposal.reply,style,approved.final_story.known_profile.get('name'))})
  good=dialogue_valid(proposal.reply,approved,diagnostic,canonical,history,request.message)
  reply=proposal.reply if good else canonical
  # Reject model expressions whose action semantics were denied. Valid ordinary
  # dialogue remains usable even when an unrelated action was discarded.
  if not diagnostic['approved'] and diagnostic['action']!='NONE' and diagnostic['reason']!='positive_reward_limited':reply=canonical;good=False
  if not good and live and calls<2:
   data=json.loads(prompt[1]['content']);data['history']=data['history'][-2:];data['memories']=data['memories'][:3]
   data['approved_result']=dict(action=diagnostic['action'],approved=diagnostic['approved'],reason=diagnostic['reason'],location=approved.scene.location_id,relationship=approved.relationships[approved.scene.character_id].status,canonical=canonical)
   data['task']='대사만 보완한다. 위 approved_result와 모순되지 않는 새 한국어 대사. 새로운 행동을 실행하지 않는다. action=NONE,target_id=null,event_outcome=null. 최신 질문에 답한다.'
   messages=[prompt[0],{'role':'user','content':json.dumps(data,ensure_ascii=False,separators=(',',':'))}]
   if sum(len(m['content'].encode()) for m in messages)<=(getattr(self.provider,'context',4096)-512)*2:
    try:
     calls+=1;fixed=self.provider.generate(messages,response_model=FinalProposal)
     fixed=FinalProposal.model_validate(fixed.model_dump() if hasattr(fixed,'model_dump') else fixed)
     if dialogue_valid(fixed.reply,approved,diagnostic,canonical,history,request.message):reply=fixed.reply
    except (StoryAIInvalidResponse,StoryAIUnavailable,StoryAIContextTooLarge,ValidationError):pass
  logger.info('final turn model_calls=%s prompt_bytes=%s elapsed=%.3f action=%s approved=%s',calls,sum(len(m['content'].encode()) for m in prompt),time.monotonic()-start,diagnostic['action'],diagnostic['approved'])
  return approved,ChatMessage(speaker='CHARACTER',character_id=approved.scene.character_id,content=' '.join([*recalled,reply])),memory_records(request.message)
