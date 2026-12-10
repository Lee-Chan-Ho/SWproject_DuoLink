"""Source frames for low-risk events; meanings are proposals, never capabilities.

The model interprets the conversation. Here we check provenance, participants,
modality, contradiction and the already established scene. Do not classify the
same experience again from lists of accomplishment verbs in both speakers.
Physical performances and binding relationship decisions keep their validators.
"""
import re
from app.services.final_evidence import clauses,grounded_clause

# A closed risk boundary, not new game policy or alternate state authority.
CONTEXT_EVENTS={
 'event_06_personal_meeting','event_07_feelings','event_09_job_offer',
 'event_13_last_campus','event_15_new_life','event_16_anniversary',
}
JOINT=re.compile(r'둘이|함께|같이|너랑|너와|(?<![가-힣])우리(?=(?:는|가|를|도)?(?:\s|[,.!?]|$))|서로|서윤(?:\s*씨)?(?:랑|와|이랑)|곁|옆')
CURRENT=re.compile(r'오늘|지금|여기|이렇게|방금|이번|이\s*(?:시간|순간|자리)|(?:함께|같이|너랑|너와).{0,8}있')
FUTURE=re.compile(r'내일|나중|다음\s*주|언젠가|앞으로|예정|계획|싶|좋겠|(?:할|갈|만날|볼)\s*거')


def contradiction(text):
 # Permission ("더 말하지 않아도 돼") is not denial of the current experience.
 # A later explicit countermand must not disappear when selecting source spans.
 value=re.sub(r'지\s*않아도(?:\s*돼(?:요)?)?','',text)
 return bool(re.search(r'거절|취소|철회|보류|하지\s*말|지\s*마(?:[.!\s]|$)|'
     r'지(?:는)?\s*(?:않았|않을|않겠|않아|않는다|않습니다|못했)|아니었|없었|싫|불편|별로|'
     r'(?:그런|그렇게한|함께한)\s*(?:일|사실|적).{0,6}없|(?<![가-힣])(?:안|못)\s|(?:동의|찬성).{0,12}(?:않|어렵|어려|수\s*없)',value))


def source_frame(source,quote=None):
 """Keep whole-speaker provenance while combining connected current clauses."""
 if quote is not None and (not quote or quote not in source):return []
 if re.search(r'(?:친구|동생|선배|그\s*사람|다른\s*사람)(?:가|이|는)|[가-힣]+(?:았|었|였|했|됐|왔|갔|봤|웠)대(?:요)?(?=$|[.!?\s])',source):return []
 parts=[]
 for part in clauses(source):
  if FUTURE.search(part) or re.search(r'(?:하면|되면|만나면|가면|오면)(?=$|[\s,.!?])|(?:갈래|할래|볼래|올래|만날래|보낼래)(?:요)?[.!?]*$',part):continue
  if grounded_clause(source,part):parts.append(part)
 if quote is not None and not any(part in quote or quote in part for part in parts):return []
 return parts


def response_to_source(reply,state):
 # A real anaphoric response needs no repeated activity noun. A new independent
 # subject is not agreement merely because the utterance starts with "나도".
 if contradiction(reply):return False
 from app.services.final_evidence import public_name_forms
 known=public_name_forms(state.final_story.known_profile.get('name'))
 for part in source_frame(reply):
  if JOINT.search(part) or any(re.search(re.escape(n)+r'(?:랑|와|과|이랑|가|이)',part) for n in known):return True
  if re.match(r'^(?:응|네|그래|맞아|좋아|고마워)(?=$|[,\s.!])',part):return True
  if re.search(r'그(?:런|렇|래|렇게|\s*말)|이런|같은\s*(?:마음|느낌|생각)',part):return True
  if re.search(r'나도|저도',part) and not re.search(r'[가-힣]{2,}(?:이|가|은|는)(?=\s)',part):return True
 return False


def source_valid(text,proposal):
    term=proposal.discussion.event_progress if proposal.discussion else None
    if term and (term.event_id!=proposal.action.target_id or term.outcome_id!=proposal.event_outcome or term.actor not in {'player','shared'}):return False
    return bool(source_frame(text,term.evidence if term else None) and not contradiction(text) and not contradiction(proposal.reply))


def anaphoric_source(frame):
    # An explicit assent is a discourse act tied by the caller to the one
    # recent delivered scene. Bare additive '나도' still needs topic alignment.
    if re.match(r'^(?:응|네|그래|맞아)(?=$|[,!.\s])',frame) and len(frame)<=100:return True
    referential=bool(re.search(r'그(?:런|렇|래|렇게|\s*(?:말|소식|날|시간))|그때|이런|나도|저도',frame)
        or re.match(r'^(?:응|네|와|정말|참|그러게|좋)(?=$|[,!.\s])',frame))
    new_subject=re.search(r'[가-힣]{2,}(?:이|가|은|는)(?=\s)',frame)
    return bool(referential and len(frame)<=100 and (not new_subject or re.search(r'그\s*(?:말|소식|날|시간)|그때|이런',frame)))


def reaction_matches_outcome(outcome,reaction):
 # NONE is an acknowledgment stance, not consent. Explicit refusal/deferral
 # never becomes acceptance, even for an outcome not requiring mutual assent.
 return reaction=='ACCEPT' if outcome.reaction_accept else reaction in {'ACCEPT','NONE'}


def contextual_event(state,bundle,text,proposal,history=()):
 eid=proposal.action.target_id
 if eid not in CONTEXT_EVENTS or eid!=state.story.active_event_id:return False
 rule=bundle.final_policy.events[eid]
 if proposal.event_outcome!=rule.positive or not reaction_matches_outcome(rule.outcomes[proposal.event_outcome],proposal.character_reaction):return False
 f=state.final_story
 event=next(e for e in bundle.events if e.event_id==eid)
 if f.remote or state.scene.location_id not in event.allowed_locations:return False
 if any(state.story.event_status.get(x)!='COMPLETED' for x in event.prerequisites):return False
 term=proposal.discussion.event_progress if proposal.discussion else None
 if term and (term.event_id!=eid or term.outcome_id!=rule.positive or term.actor not in {'player','shared'}):return False
 parts=source_frame(text,term.evidence if term else None)
 if not parts or contradiction(text) or not response_to_source(proposal.reply,state):return False
 frame=' '.join(parts)
 # Contextual references may span sentences. The saved current scene is the
 # witness; the proposal's EVENT/ACCEPT labels alone are insufficient.
 joint=bool(JOINT.search(frame));current=bool(CURRENT.search(frame))
 if eid=='event_06_personal_meeting':
  if not f.facts.get('personal_meeting'):return False
  statements=[p for p in parts if not re.search(r'[가-힣]+자[.!。]*$|(?:추천|설명|알려).{0,6}(?:줘|주세요)[.!。]*$',p)]
  if joint and current and statements and len(re.sub(r'[^가-힣A-Za-z0-9]','',frame))>=10 and any(JOINT.search(p) or CURRENT.search(p) for p in statements):return True
  # Short assent is meaningful only against the most recent delivered current
  # scene statement. Never borrow an old offer across an intervening topic.
  recent=history[-1] if history else None
  if (recent and recent.speaker=='CHARACTER' and not state.pending_actions
      and not (proposal.discussion and any(getattr(proposal.discussion,k) for k in ['meeting','reference','movement','offers','roles','topic']))):
   prior=' '.join(source_frame(recent.content))
   return bool(JOINT.search(prior) and CURRENT.search(prior) and
       anaphoric_source(frame) and len(frame)<=60)
  return False
 # Other scene families share source-frame/assent handling but keep their
 # domain-specific evidence or authored context. No generic EVENT success for
 # graduation, conflict resolution, dating, future agreement or proposal.
 domains={
  'event_07_feelings':r'마음|감정|관계|속마음|가치관|소중|편안|긴장|서로.{0,15}알',
  'event_09_job_offer':r'취업|합격|회사|진로',
  'event_13_last_campus':r'캠퍼스|학교|강의실|프로젝트|추억',
  'event_15_new_life':r'직장|회사|새로운?\s*생활',
  'event_16_anniversary':r'기념일|함께한\s*(?:날|시간)|처음\s*만난',
 }
 if not re.search(domains[eid],frame):
  # An anaphoric response can use the one most recent delivered event topic.
  # This supplies relevance only, not performance, consent or a future fact.
  recent=history[-1] if history else None
  if not (term and recent and recent.speaker=='CHARACTER' and f.discussion.scene_event_id==eid and not state.pending_actions):return False
  if proposal.discussion and any(getattr(proposal.discussion,k) for k in ['meeting','reference','movement','offers','roles','topic','activity']):return False
  topic=[p for p in clauses(recent.content) if not FUTURE.search(p) and grounded_clause(recent.content,p,question=True)]
  if contradiction(recent.content) or not any(re.search(domains[eid],p) for p in topic):return False
  # A new independent subject is a topic change, not assent to the old topic.
  if not anaphoric_source(frame):return False
  return True

 # A topic reference/question or an invitation is not an actual acknowledgment.
 if re.search(r'해\s*(?:줘|주세요|줄래)|알려\s*줘|추천|설명해',frame):return False
 if eid=='event_13_last_campus' and not re.search(r'처음|그때|그동안|기억|추억|돌아|떠올|함께한',frame):return False
 if eid in {'event_07_feelings','event_13_last_campus','event_16_anniversary'}:
  return joint and bool(re.search(r'나는|저는|나도|저도|내\s|제\s|너|우리|서로|함께|같이|처음',frame))
 if eid=='event_09_job_offer':return bool(re.search(r'축하|다행|기쁘|기뻐|잘됐|응원',frame))
 # For the current career/life episode, domain + recipient + actual responsive
 # NPC utterance above ground the model's support meaning. Do not reclassify
 # the same supportive source using three required approval verbs.
 if eid=='event_15_new_life':return bool(re.search(r'네|너|서윤|서로|우리',frame))
 return False
