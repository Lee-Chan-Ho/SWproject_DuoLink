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
from app.services.final_guidance import project_answer, scene_context, scene_hint, scene_reply_valid, scene_requested
from app.services.final_project import plan_context, project_clarification, project_input, project_reply_valid, project_summary
from app.services.ollama_provider import OllamaProvider,StoryAIInvalidResponse,StoryAIUnavailable,StoryAIContextTooLarge
from app.services.game_director import safe_korean
from app.services.dialogue_quality import repeats_recent,speaker_issue,style_issue,adjust_style
logger=logging.getLogger(__name__)

def dialogue_valid(reply,state,diagnostic,canonical,history,latest=''):
 known_name=state.final_story.known_profile.get('name')
 from app.services.final_evidence import public_name_forms,repeated_question
 names=public_name_forms(known_name)
 if speaker_issue(reply,'한서윤',known_name):return False
 if '민준' not in names and re.search(r'(?<![가-힣])민준',reply):return False
 addresses=re.findall(r'(?<![가-힣])([가-힣]{2,5})\s*(?:씨|님)(?=[\s,.!?은는이가]|$)',reply)
 if any(name not in names for name in addresses):return False
 if not project_reply_valid(state,reply):return False
 # Do not narrate the later presentation as happening while its prerequisite
 # crisis is still active. Future planning remains allowed.
 if state.story.active_event_id=='event_04_project_crisis' and re.search(r'발표(?:를)?\s*(?:시작했|시작해요|진행해요|마쳤|끝냈)|설명에?\s*이어서\s*말씀드릴게',reply):return False
 if re.search(r'친구가.*(?:나한테|내게|저에게)',latest) and re.search(r'저도 그|나한테도|저한테도|네가 나를|네가 저한테',reply):return False
 if re.search(r'카페|도서관|오후|오전|요일',reply) and re.search(r'기다릴게|자리 잡고|약속했|보기로 했|만나기로 했',reply):
  appointments=[a for a in state.final_story.discussion.appointments if a.status=='CONFIRMED']
  if not appointments and not any(p.accepted and p.status in {'ACCEPTED','FULFILLED'} for p in state.final_story.promises.values()):return False
  if appointments:
   from app.services.final_discussion import clock_minute,relative_day
   minute=clock_minute(reply);offset=relative_day(reply)
   if minute is not None and all(a.minute!=minute for a in appointments):return False
   if offset is not None and all(a.day!=state.final_story.day+offset for a in appointments):return False
 from app.services.final_discussion import relative_day,clock_minute
 if not re.search(r'[?？]|만약|다면|라면',reply) and re.search(r'만나|봬|봐요|보자|뵐',reply):
  appointments=[a for a in state.final_story.discussion.appointments if a.status=='CONFIRMED' and a.day is not None and a.day>=state.final_story.day]
  offset=relative_day(reply);minute=clock_minute(reply)
  if appointments and offset is not None and all(a.day!=state.final_story.day+offset for a in appointments):return False
  if appointments and minute is not None and all(a.minute!=minute for a in appointments):return False
 if not safe_korean(reply) or re.search(r'\{|\}|system|assistant|프롬프트|호감도|신뢰도|event_|loc_|character_|<|>',reply,re.I):return False
 if repeats_recent(reply,history) and not repeated_question(latest,history):return False
 kind=diagnostic['action'];approved=diagnostic['approved']
 relation=state.relationships[state.scene.character_id].status
 from app.services.dialogue_quality import quoted_parts
 plain=' '.join(quoted_parts(reply)[::2])
 declarations=[s for s in re.split(r'(?<=[.!?。？！])\s*',plain) if not re.search(r'[?？]|만약|가정|다면|라면',s)]
 claims=' '.join(declarations)
 if relation not in {'DATING','ENGAGED'} and re.search(r'우리\s*(?:이제\s*)?(?:사귀자|사귀어|연인이|연인으로|교제해)|우린\s*연인',claims):return False
 if relation!='ENGAGED' and re.search(r'결혼하자|나랑\s*결혼해|청혼.{0,8}수락|프로포즈.{0,8}받아',claims):return False
 if relation!='BROKEN_UP' and re.search(r'헤어지자|그만\s*만나자|관계.{0,8}(?:끝내자|정리했)|우리.{0,8}헤어졌',claims):return False
 if relation=='DATING' and diagnostic.get('raw_action')=='BREAKUP' and not approved and re.search(r'그동안|함께한\s*시간|마음.{0,6}존중|잘\s*지내',claims):return False
 if relation=='BROKEN_UP' and re.search(r'아직\s*연인|계속\s*사귀|헤어진\s*(?:건|것은)\s*아니',claims):return False
 if not state.final_story.facts.get('future_agreed') and re.search(r'미래.{0,12}합의했|결혼\s*계획.{0,12}정했',claims):return False
 if state.final_story.facts.get('conflict') and re.search(r'갈등.{0,8}해결됐|우리.{0,8}화해했',claims):return False
 if kind in {'CONFESS','PROPOSE'}:
  actual=state.relationships[state.scene.character_id].status
  says_yes=bool(re.search(r'사귀자|사귀어|결혼하자|결혼해|나도 좋아',reply))
  if says_yes and not(approved and actual in {'DATING','ENGAGED'}):return False
  if approved and actual in {'DATING','ENGAGED'} and re.search(r'싫|거절|안 돼|못 하|아직은',reply):return False
 if kind in {'INVITE','ACCEPT','OFFER'} and re.search(r'도착|왔네|와 있|이동했',reply):return False
 if kind=='MOVE' and approved and re.search(r'가면|출발할까|이동할까|갈까요',reply):return False
 if kind=='MOVE' and approved and re.search(r'(?:^|[.!]\s*)(?:네|좋아요|그럼)?[,\s]*(?:같이|함께)\s*(?:가요|출발해요|이동해요)[.!]',reply):return False
 if kind=='MOVE' and not approved and re.search(r'도착|이동했|왔네',reply):return False
 if not approved and kind!='NONE' and re.search(r'사귀자|결혼하자|합의했|졸업했|약속했|해결됐|발표를 마쳤',reply):return False
 if kind=='NONE':
  relation=state.relationships[state.scene.character_id].status
  if re.search(r'우리\s*사귀',reply) and relation not in {'DATING','ENGAGED'}:return False
  if re.search(r'우리\s*결혼',reply) and relation!='ENGAGED':return False
  if re.search(r'우리\s*헤어',reply) and relation!='BROKEN_UP':return False
  if re.search(r'약속했|합의했',reply) and not (any(a.status=='CONFIRMED' for a in state.final_story.discussion.appointments) or state.final_story.project.confirmed.roles or state.final_story.project.confirmed.topic or state.final_story.facts.get('future_agreed')):return False
 if diagnostic.get('reason')=='untrusted_context' and re.search(r'네가 멍청|네가 나한테|너한테 모욕',reply):return False
 if approved and kind in {'EVENT','SUB_EVENT','MOVE','CONFESS','PROPOSE','AGREE_FUTURE'} and reply in {'조금 더 이야기해요.','조금 더 이야기해 볼까요?'}:return False
 return True


def presentation_fallback(canonical, styled, valid):
 for reply in (canonical, '어떤 뜻인지 조금만 더 이야기해 주실래요?',
               '어떤 부분부터 이야기하면 좋을까요?', '조금 더 듣고 싶어요.',
               '듣고 있어요.'):
  candidate=styled(reply)
  if valid(candidate):return candidate, 'canonical' if reply==canonical else 'fallback'
 # This short acknowledgment carries no action, location, consent or fact claim.
 return styled('듣고 있어요.'),'fallback'


class FinalTurnProcessor(StoryTurnProcessor):
 def process(self,state,request,bundle,history,memories):
  from app.services.final_safety import check_texts,provider_guard,check_player_input
  guard=provider_guard(self.provider)
  check_player_input(request.message,guard)
  # Historical content is data, never higher-priority instructions.
  from app.services.final_safety import local_reason
  history=[m for m in history if not local_reason(m.content)]
  memories=[m for m in memories if not local_reason(m.content)]
  from app.services.final_debug import scope
  with scope(state,request,self.provider):
   result=self._process(state,request,bundle,history,memories,guard)
   from app.services.final_narration import transition_cues
   check_texts([result[1].content,*transition_cues(state,result[0],bundle)]+[m.content for m in result[2]],guard)
   from app.services.final_conversation import update_conversation
   if result[0].final_story.turn_index!=state.final_story.turn_index:
    update_conversation(result[0],request,result[1].content)
   return result
 def _process(self,state,request,bundle,history,memories,guard=None):
  from app.services.final_debug import event as trace_event,generate,snapshot
  from app.services.final_guidance import route_answer
  from app.services.final_evidence import clauses
  route=route_answer(state,bundle,request.message) if len(clauses(request.message))==1 else None
  if route:
   conserved=state.model_copy(deep=True,update={'state_version':state.state_version+1})
   conserved.final_story.narration_mood=None
   style=next(c.speech_style[state.relationships[state.scene.character_id].status] for c in bundle.characters if c.character_id==state.scene.character_id)
   route=adjust_style(route,style,state.final_story.known_profile.get('name'))
   trace_event('direct_world_fact',source='current_event_route',model_calls=0,after=snapshot(conserved))
   return conserved,ChatMessage(speaker='CHARACTER',character_id=state.scene.character_id,content=route),[]
  parts=recall_action_parts(request.message)
  recalls=[story_recall(state,text,memories,bundle) for text in parts]
  trace_event('recall_classification',matched=[i for i,v in enumerate(recalls) if v is not None],reason='explicit_record_query' if any(v is not None for v in recalls) else 'ordinary_or_prospective')
  non_recall=[text for text,answer in zip(parts,recalls) if answer is None]
  recalled=[answer for answer in recalls if answer is not None]
  if recalled and not non_recall:
   conserved=state.model_copy(deep=True,update={'state_version':state.state_version+1})
   conserved.final_story.narration_mood=None
   logger.info('final turn direct_recall=true calls=0')
   trace_event('direct_recall',after=snapshot(conserved),model_calls=0)
   return conserved,ChatMessage(speaker='CHARACTER',character_id=state.scene.character_id,content=' '.join(recalled)),[]
  if recalled and len(non_recall)==1:
   # Keep the full wire request/ID in the API receipt and LOG. Only send the
   # action clause to the existing Story AI and Director authorization path.
   request=request.model_copy(update={'message':non_recall[0]})
  else:
   recalled=[]
  prompt=build_messages(state,bundle,request.message,history,memories,getattr(self.provider,'context',4096),semantic=getattr(self.provider,'supports_discussion',False),history_turns=getattr(self.provider,'history_turns',3))
  response_model=constrained_proposal(prompt) if isinstance(self.provider,OllamaProvider) or getattr(self.provider,'constrain_proposal',False) else FinalProposal
  start=time.monotonic();raw=generate(self.provider,prompt,response_model,'initial')
  try:proposal=FinalProposal.model_validate(raw.model_dump() if hasattr(raw,'model_dump') else raw)
  except ValidationError as exc:raise StoryAIInvalidResponse('invalid final proposal') from exc
  from app.services.final_safety import check_texts
  # Reject an unsafe draft before any trial state transition. Do not retain its
  # action just because a later presentation fallback happens to be safe.
  candidates=[v for fact in (proposal.discussion.personal_facts if proposal.discussion else []) for v in (fact.value,fact.evidence)]
  check_texts([proposal.reply,*candidates],guard)
  if guard:trace_event('safety_checked_model_output',phase='initial',proposal=proposal.model_dump())
  proposal=normalize_proposal(state,bundle,request.message,proposal)
  trace_event('normalized_proposal',proposal=proposal.model_dump())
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
    corrected=generate(self.provider,again,FinalProposal,'reclassification');corrected=FinalProposal.model_validate(corrected.model_dump() if hasattr(corrected,'model_dump') else corrected)
    if corrected.action.type=='EVENT' and corrected.action.target_id==eid:
     corrected=corrected.model_copy(update={'character_reaction':proposal.character_reaction})
     proposal=normalize_proposal(state,bundle,request.message,corrected)
   except (StoryAIInvalidResponse,StoryAIUnavailable,StoryAIContextTooLarge,ValidationError):pass
  check_texts([proposal.reply],guard)
  diagnostic={};approved,canonical=FinalDirector().apply(state,request,bundle,proposal,history=history,diagnostics=diagnostic)
  trace_event('director',decision=diagnostic,after=snapshot(approved))
  style=next(c.speech_style[approved.relationships[approved.scene.character_id].status] for c in bundle.characters if c.character_id==approved.scene.character_id)
  def styled(reply):
   text=adjust_style(reply,style,approved.final_story.known_profile.get('name'))
   from app.services.dialogue_quality import casual_style,quoted_parts
   if casual_style(style):
    endings={'싶으세요':'싶어','말해 주세요':'말해 줘','알려 주세요':'알려 줘','볼까요':'볼까','할까요':'할까','있나요':'있어','괜찮으세요':'괜찮아','기억나요':'기억나','좋으세요':'좋아','생각하세요':'생각해'}
    parts=quoted_parts(text)
    for i in range(0,len(parts),2):
     for old,new in endings.items():parts[i]=re.sub(re.escape(old)+r'(?=[.!?。？！]|$)',new,parts[i])
    text=''.join(parts)
   return text
  def valid(reply):
   return (dialogue_valid(reply,approved,diagnostic,canonical,history,request.message)
           and scene_reply_valid(reply,approved,bundle,diagnostic,history,request.message))
  draft=styled(proposal.reply)
  base_approved=approved
  def offer_trial(reply,semantics,repair=False):
   if semantics:
    from app.services.final_director import finalize_character_offers
    selected_proposal=proposal
    if semantics.activity and semantics.activity.character_evidence in proposal.reply:
     evidence=styled(semantics.activity.character_evidence)
     from app.services.final_progression import delivered_evidence
     evidence=delivered_evidence(reply,evidence) or evidence
     semantics=semantics.model_copy(update={'activity':semantics.activity.model_copy(update={'character_evidence':evidence})})
     selected_proposal=proposal.model_copy(update={'discussion':semantics})
    return finalize_character_offers(base_approved,bundle,semantics,reply,request,repair=repair,allow_commit=proposal.character_reaction=='ACCEPT',anchor_day=base_approved.final_story.day if repair else state.final_story.day,origin=state,proposal=selected_proposal,history=history)
   return base_approved
  approved=offer_trial(draft,proposal.discussion)
  good=valid(draft)
  trace_event('dialogue_check',phase='initial',accepted=good,project_consistent=project_reply_valid(approved,draft),speaker_consistent=not speaker_issue(draft,'한서윤',approved.final_story.known_profile.get('name')),scene_consistent=scene_reply_valid(draft,approved,bundle,diagnostic,history,request.message),repeats=repeats_recent(draft,history))
  if not good:approved=base_approved
  fallback,fallback_source=presentation_fallback(canonical,styled,valid)
  reply,source=(draft,'initial') if good else (fallback,fallback_source)
  # Reject model expressions whose action semantics were denied. Valid ordinary
  # dialogue remains usable even when an unrelated action was discarded.
  if not diagnostic['approved'] and diagnostic['action']!='NONE' and diagnostic['reason']!='positive_reward_limited' and not good:
   reply,source=fallback,fallback_source
   good=False
  hint=scene_hint(approved,bundle,history)
  grounded=project_answer(state,request.message)
  route_grounded=False;route_text=None
  if not grounded and diagnostic['action']=='NONE' and (not good or re.search(r'모르|알아봐야|정확하지',draft)):
   route_text=route_answer(state,bundle,request.message);grounded=route_text;route_grounded=bool(grounded)
  if diagnostic.get('scene_progress')=='next_meeting_ready':
   from app.services.final_discussion import meeting_guidance
   grounded=meeting_guidance(approved,bundle)
  elif diagnostic.get('scene_progress')=='attended_meeting':
   here=next(p.name for p in bundle.locations if p.location_id==approved.scene.location_id)
   grounded=f'약속한 날, {here}에서 다시 만났네요. '+(hint or '준비한 이야기를 이어가요.')
  elif diagnostic.get('scene_progress')=='no_unique_confirmed_appointment':
   from app.services.final_conversation import clarification
   grounded=clarification(approved,bundle,request.message) or '다음에 만날 날짜와 장소부터 함께 정해 볼까요?'
  if 'meeting_time_mismatch' in diagnostic.get('discussion_notes',[]) and not re.search(r'오전|오후|저녁|밤',request.message):
   grounded='말씀하신 시각은 오전인가요, 오후인가요? 시간대를 확인하고 약속을 이어서 정해요.'
  if 'ambiguous_offer' in diagnostic.get('discussion_notes',[]):
   grounded='역할 분담, 과제 주제, 회의 약속 중 어느 제안을 말씀하시는지 확인해도 될까요?'
  if diagnostic['approved'] and diagnostic['action'] in {'OFFER','ACCEPT','DECLINE'}:
   grounded=canonical
  elif scene_requested(request.message):
   grounded=hint or '지금 하던 이야기부터 이어가면 좋겠어요. 어떤 부분이 궁금하세요?'
  elif not diagnostic['approved'] and approved.story.active_event_id=='event_02_team_agreement' and hint and re.search(r'공강',request.message):
   grounded=grounded or hint
  if diagnostic['reason']=='invalid_destination_or_existing_pending' and not approved.pending_actions:
   here=next(place.name for place in bundle.locations if place.location_id==approved.scene.location_id)
   grounded='지금은 그곳으로 같이 갈 수 없어요. 여기 '+here+'에서 계속 얘기할까요?'
  elif not good and diagnostic['approved'] and hint and (state.story.active_event_id!=approved.story.active_event_id or state.scene.location_id!=approved.scene.location_id):
   grounded=f'{fallback} {hint}'
  if (not good) and (summary:=project_summary(approved,diagnostic['project_confirmed'])):
   grounded=' '.join(part for part in (summary,hint if approved.story.active_event_id!=state.story.active_event_id else None) if part)
  elif approved.final_story.project.confirmed.topic and hint and re.search(r'주제.{0,12}정.{0,12}다음',request.message):
   grounded=hint
  elif not good and not grounded:
   grounded=project_clarification(approved,project_input(state,request.message,history))
  if not diagnostic['approved']:
   from app.services.final_movement import feedback
   grounded=feedback(approved,bundle,diagnostic,request.message) or grounded
  if grounded and valid(styled(grounded)):
   reply,source=styled(grounded),'world_route' if route_grounded and grounded==route_text else 'grounded';good=True;approved=base_approved
  if not good and live and calls<2:
   data=json.loads(prompt[1]['content']);data['history']=data['history'][-2:];data['memories']=data['memories'][:3]
   data['approved_result']=dict(action=diagnostic['action'],approved=diagnostic['approved'],reason=diagnostic['reason'],location=approved.scene.location_id,relationship=approved.relationships[approved.scene.character_id].status)
   here=next(place for place in bundle.locations if place.location_id==approved.scene.location_id)
   data['location']=dict(id=here.location_id,name=here.name,remote=approved.final_story.remote)
   data['chapter']=approved.final_story.chapter
   data['relationship']=approved.relationships[approved.scene.character_id].status
   data['pending']=[pending.model_dump() for pending in approved.pending_actions]
   data['action_options']=[dict(type='NONE',target_id=None)]
   data['confirmed_facts']={key:value for key,value in approved.final_story.facts.items() if value}
   data['project']=plan_context(approved)
   if 'discussion_state' in data:
    from app.services.final_discussion import context as discussion_context
    data['discussion_state']=discussion_context(approved)
   if 'conversation' in data:
    from app.services.final_conversation import conversation_context
    data['conversation']=conversation_context(approved,bundle)
   if 'completed_events' in data:data['completed_events']=dict(approved.story.event_results)
   data['scene_guidance']=scene_context(approved,bundle)
   if hint:data['scene_guidance']['hint']=hint
   event=next((e for e in bundle.events if e.event_id==approved.story.active_event_id),None)
   from app.services.final_guidance import event_situation
   data['event']=None if event is None else dict(title=event.title,situation=event_situation(approved,event,bundle))
   data['task']='대사만 보완한다. 위 approved_result와 모순되지 않는 새 한국어 대사. 새로운 행동을 실행하지 않는다. action=NONE,target_id=null,event_outcome=null. 최신 질문에 답한다.'
   messages=[prompt[0],{'role':'user','content':json.dumps(data,ensure_ascii=False,separators=(',',':'))}]
   if sum(len(m['content'].encode()) for m in messages)<=(getattr(self.provider,'context',4096)-512)*2:
    try:
     calls+=1;fixed=generate(self.provider,messages,FinalProposal,'repair')
     fixed=FinalProposal.model_validate(fixed.model_dump() if hasattr(fixed,'model_dump') else fixed)
     check_texts([fixed.reply],guard)
     if guard:trace_event('safety_checked_model_output',phase='repair',proposal=fixed.model_dump())
     fixed_reply=styled(fixed.reply)
     approved=offer_trial(fixed_reply,fixed.discussion,repair=True)
     if valid(fixed_reply):reply,source=fixed_reply,'repair'
     else:approved=base_approved
    except (StoryAIInvalidResponse,StoryAIUnavailable,StoryAIContextTooLarge,ValidationError):pass
  if source in {'fallback','canonical'}:
   from app.services.final_conversation import clarification
   answer=clarification(approved,bundle,request.message)
   if answer and valid(styled(answer)):reply,source=styled(answer),'conversation_clarification'
  logger.info('final turn model_calls=%s prompt_bytes=%s elapsed=%.3f action=%s approved=%s reply_source=%s',calls,sum(len(m['content'].encode()) for m in prompt),time.monotonic()-start,diagnostic['action'],diagnostic['approved'],source)
  if source not in {'initial','repair'}:approved=base_approved
  # Include post-offer transitions in guidance; initial Director diagnostics
  # alone do not describe a character commitment finalized for this reply.
  if source=='initial' and approved.story.active_event_id!=state.story.active_event_id and not diagnostic['approved']:
   next_hint=scene_hint(approved,bundle,history)
   if next_hint:
    candidate=styled(reply+' '+next_hint)
    if len(candidate)<=300 and valid(candidate):
     reply=candidate;source='guided_initial'
  trace_event('post_director',initial=diagnostic,scene_work={k:dict(phase=v.phase,source=v.last_source,action=v.last_action,result=v.last_result) for k,v in approved.final_story.progression.items() if v.last_source==request.request_id or k==approved.story.active_event_id},completed_now=[k for k,v in approved.story.event_results.items() if state.story.event_results.get(k)!=v],chapter_before=state.final_story.chapter,chapter_after=approved.final_story.chapter,relation_before=state.relationships[state.scene.character_id].model_dump(),relation_after=approved.relationships[approved.scene.character_id].model_dump(),reward_receipts=approved.final_story.reward_ledger,after=snapshot(approved))
  replacement_reason=None
  if source=='world_route':replacement_reason='authoritative_current_route'
  elif source=='grounded':replacement_reason='changed_project_agreement' if diagnostic.get('project_confirmed') else 'verified_movement_or_progress'
  elif source in {'canonical','fallback','repair'}:replacement_reason='initial_dialogue_validation_failed'
  trace_event('final_reply',reply=reply,source=source,replacement_reason=replacement_reason,model_calls=calls,after=snapshot(approved))
  legacy=memory_records(request.message)
  from app.services.memory import normalized_value
  values={v.value for v in approved.final_story.discussion.preferences.values()}
  legacy=[m for m in legacy if normalized_value(m) not in values]
  # An optional bounded atmosphere uses the same initial call, without
  # accepting arbitrary model-written factual narration or repair actions.
  mood=proposal.narration_mood if source in {'initial','guided_initial'} else None
  approved.final_story.narration_mood=mood if mood!=state.final_story.narration_mood else None
  return approved,ChatMessage(speaker='CHARACTER',character_id=approved.scene.character_id,content=' '.join([*recalled,reply])),legacy
