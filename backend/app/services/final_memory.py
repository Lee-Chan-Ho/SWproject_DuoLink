"""Player declarations and direct recall. Engine records remain the source of story facts."""
import re
from app.services.action_resolver import clean
from app.services.final_language import safe_evidence
from app.services.memory import extract_memories,normalized_value
from app.services.final_resolver import disclosure

def declarations(text):
 if not safe_evidence(text) or '?' in text or '？' in text:return {}
 result={}
 for sentence in re.split(r'[.!。]+',text):
  t=sentence.strip()
  t=re.sub(r'^(?:(?:아|어|저기)[,\s]+)?(?:안녕하세요|반가워요|반갑습니다)[~,\s]+','',t)
  intro=re.match(r'^(?:전|저는|나는|난)\s*([가-힣A-Za-z]{1,30}?)(?:이라고|라고)\s*(?:해요|합니다|해)(?=\s|$)',t)
  if intro:result['name']=intro[1]
  # Korean self-introductions after an actual greeting can omit '저는'.
  bare=re.fullmatch(r'([가-힣]{2,5})(?:이라고|라고)\s*(?:합니다|해요|해)',t)
  if bare and re.search(r'안녕하세요|반갑',text) and not re.search(r'친구|동생|선배|제3자|[\"“”‘’]',text):result['name']=bare[1]
  for field in ['name','major','career_goal','introduction','age','year','semester','gender']:
   value=disclosure(t,field)
   if value is not None:result[field]=value;continue
  # Same first-person semantics, including explicit correction, not quoted third parties.
  t=re.sub(r'^(?:아니요[, ]*|정정할게요[, ]*|아까 잘못 말했어요[, ]*)','',t)
  for field,pat in {
   'name':r'(?:저는|나는)\s*([가-힣A-Za-z]{1,30}?)(?:이라고 해요|라고 해요|이라고 합니다|라고 합니다)',
   'major':r'(?:저는|나는|제 전공은|내 전공은)\s*(.{1,100}?)(?:을 전공해요|를 전공해요| 전공이에요| 전공입니다)',
   'career_goal':r'(?:저는|나는)\s*(.{1,100}?)(?:이 되고 싶어요|가 되고 싶어요|을 꿈꿔요|를 꿈꿔요)'
  }.items():
   m=re.fullmatch(pat,t)
   if m:result[field]=m[1]
 return result

def record_disclosures(state,request):
 f=state.final_story
 known_name=f.known_profile.get('name')
 if known_name and safe_evidence(request.message) and re.search(
     rf'(?:제|내)\s*이름은?\s*{re.escape(known_name)}(?:이|가)?\s*아니',request.message
 ) and not re.search(r'[?？]',request.message):
  f.known_profile.pop('name')
  f.disclosure_sources.pop('name',None)
  f.disclosure_message_ids.pop('name',None)
 for k,v in declarations(request.message).items():f.known_profile[k]=v;f.disclosure_sources[k]=request.request_id

def memory_records(text):
 # Name/major/career live only in known_profile; no duplicate name memory row.
 return [m for m in extract_memories(text) if m.fact_type!='player_name'] if safe_evidence(text) else []

_REMEMBER = r'기억(?:해요|해|하세요|하시나요|하나요|나요|나|하니|하시죠)'
_WHAT = rf'(?:뭐(?:였|이었)?(?:죠|지)|뭐예요|뭐야|뭐였는지\s*{_REMEMBER})'
_QUESTION = rf'(?:{_WHAT}|{_REMEMBER})'
_PREFIX = r'(?:(?:아까|방금|전에)\s*(?:말(?:했던|한)\s*)?)?'
_RECALL = {
    'player_name': [rf'{_PREFIX}(?:제|내)\s*이름(?:이|은|을)?\s*{_QUESTION}',
                    r'(?:제가|내가)\s*이름\s*뭐라고\s*했(?:죠|지|어요)'],
    'food': [rf'{_PREFIX}(?:제가|내가)\s*(?:좋아하는|좋아한다고\s*(?:한|했던))\s*음식(?:이|은|을)?\s*{_QUESTION}'],
    'likes': [rf'{_PREFIX}(?:제가|내가)\s*뭘\s*좋아한다고\s*했는지\s*{_REMEMBER}',
              rf'{_PREFIX}(?:제|내)\s*취향(?:이|은|을)?\s*{_QUESTION}'],
    'preference': [rf'{_PREFIX}(?:제|내)\s*취미(?:가|는|를)?\s*{_QUESTION}'],
    'exam_time': [r'(?:(?:오늘|내일|모레)\s*)?(?:(?:제가|내가)\s*)?시험(?:은|이|을)?\s*몇\s*시(?:라고\s*했(?:죠|지|어요)|에\s*본다고\s*했(?:죠|지|어요))',
                  rf'(?:(?:오늘|내일|모레)\s*)?(?:(?:제|내)\s*)?시험\s*시간(?:이|은|을)?\s*{_QUESTION}'],
}
_KNOWN_FOODS = frozenset({'떡볶이','피자','치킨','라면','초밥','파스타','김밥','햄버거','김치찌개','초콜릿','초콜렛'})
UNKNOWN_RECALL = '미안해요, 정확히 기억나지 않아요.'


def recall_kind(text):
    text = re.sub(r'[.!?~。？！]+$', '', text.strip()).strip()
    if any(c in text for c in ('\n','\r','"',"'",'“','”','‘','’','`')):
        return None
    for kind, patterns in _RECALL.items():
        if any(re.fullmatch(pattern, text) for pattern in patterns):
            return kind
    return None


def recall(state,text,memories):
 kind=recall_kind(text)
 if kind is None:
  key='major' if re.fullmatch(r'(?:제|내) 전공(?:이|가|은|을)? (?:뭐였죠|뭐예요|기억해요|기억나|기억해)',clean(text)) else 'career_goal' if re.fullmatch(r'(?:제|내) (?:희망\s*진로|진로|꿈)(?:이|가|은|는|을|를)? (?:뭐였죠|뭐예요|기억해요|기억나|기억해)',clean(text)) else None
  if key is None and re.fullmatch(r'(?:제가|내가)\s*(?:어떤|무슨)\s*일(?:을)?\s*(?:하고|하)(?:\s*)싶다고\s*했는지\s*기억(?:나|해|해요)',clean(text)):key='career_goal'
  if key is None:return None
 else:key='name' if kind=='player_name' else None
 f=state.final_story
 casual=state.relationships[state.scene.character_id].status in {'FRIENDS','DATING','ENGAGED'}
 if key:
  value=f.known_profile.get(key);label={'name':'이름','major':'전공','career_goal':'희망 진로'}[key]
  if value:
   particle='이라고' if '가'<=value[-1]<='힣' and (ord(value[-1])-0xac00)%28 else '라고'
   return '말해 준 '+label+('는 ' if key=='career_goal' and label.endswith('로') else '은 ')+value+particle+(' 기억하고 있어.' if casual else ' 기억하고 있어요.')
  return '아직 직접 들은 '+label+'은 '+('없어. 알려 줄래?' if casual else '없어요. 알려 주실래요?')
 types={'food':{'favorite_food','likes'},'likes':{'likes'},'preference':{'preference'},'exam_time':{'exam_time'}}[kind]
 facts=sorted(memories,key=lambda m:(m.fact_type!='favorite_food' if kind=='food' else False,-m.source_message_id))
 fact=next((m for m in facts if m.fact_type in types and normalized_value(m) and (kind!='food' or m.fact_type!='likes' or normalized_value(m) in _KNOWN_FOODS)),None)
 if fact:
  value=normalized_value(fact)
  return value+(' 좋아한다고 했지.' if casual else ' 좋아한다고 하셨죠.') if kind in {'food','likes'} else '직접 말해 준 내용은 '+value+('였지.' if casual else '였어요.')
 return '그건 아직 직접 '+('듣지 못했어. 어떤 걸 좋아해?' if casual else '듣지 못했어요. 어떤 걸 좋아하세요?')

def known_memories(state,memories):
 result=[dict(subject='PLAYER',type=k,value=v,source_request_id=state.final_story.disclosure_sources[k]) for k,v in state.final_story.known_profile.items()]
 for v in reversed(list(state.final_story.discussion.preferences.values())):
  result.append(dict(subject='PLAYER',type=v.category,value=v.value,attitude=v.attitude,source_request_id=v.source_request_id))
 for m in memories:
  value=normalized_value(m)
  if value is not None and m.fact_type!='player_name' and not any(item.get('value')==value for item in result):result.append(dict(subject='PLAYER',type=m.fact_type,value=value,source_message_id=m.source_message_id))
 return result


# Recall is a read of durable, session-scoped facts. Generated dialogue and the
# player's question are never proof that an event, relationship or promise exists.
_RECALL_CUE = re.compile(
    r'기억(?:하|해|나|났)|(?:떠올|회상)|'
    r'(?:했|였|갔|있었|됐|됐었|되었|했었|갔었|었|았)(?:는지|지|죠|어|어요|나요|을까)|'
    r'(?:한|갔던|했던)\s*적(?:이)?\s*(?:있|없)|'
    r'(?:어떤|무슨)\s*(?:사이|관계)|(?:연인|친구)\s*사이\s*(?:맞지|맞나요)|(?:뭘|뭐를|무엇을)\s*(?:했|같이 했|합의)|'
    r'(?:결과|기록|기억)\s*(?:알려|말해)'
)
_RELATION = re.compile(r'어떤\s*(?:사이|관계)|(?:우리|둘이).*(?:연인|사귀|사귄|약혼|교제|헤어졌|관계)')
_FUTURE = re.compile(r'(?:미래|앞으로|결혼|함께 살).*(?:합의|계획|준비하기로)|(?:합의|계획).*(?:미래|결혼|앞으로)')
_PROJECT = re.compile(r'과제|프로젝트|발표')
_TRAVEL = re.compile(r'여행|해외|비행기')
_PROMISE = re.compile(r'약속|(?:가|만나|보기|하기)로\s*(?:했|한)')
_PAST_RELATION = re.compile(r'예전에|과거에|전에|그때|한때|었던|한 적|했었|였었')
_RELATION_LABELS = {
    'NEW': '처음 만난 사이', 'ACQUAINTED': '서로 알아가는 사이',
    'FRIENDS': '친구 사이', 'DATING': '연인 사이',
    'BROKEN_UP': '헤어진 사이', 'ENGAGED': '약혼한 사이',
}
_PROMISE_LABELS = {
    'PROPOSED': '제안만 있고 서로 합의하지 않았',
    'ACCEPTED': '서로 가기로 합의했',
    'FULFILLED': '서로 가기로 했고 실제로 함께 갔',
    'CANCELLED': '취소됐', 'EXPIRED': '기한이 지났',
}


def _unknown(casual):
    return '그 일은 확인된 기록이 없어.' if casual else '그 일은 확인된 기록이 없어요.'


def _promise_recall(text, story, bundle, casual):
    for location in bundle.locations:
        name = re.escape(location.name)
        # Bound the location and the object of the question, so an invented
        # destination cannot be confirmed merely by mentioning a real place.
        loc_question = (
            rf'(?:우리가|우리|둘이|전에|예전에|그때|아까|혹시|일전에)?\s*'
            rf'{name}(?:에|로|에서|에 대해| 얘기를 했을 때)?\s*'
            r'(?:같이 |함께 |실제로 |했던 |하기로 한 |지킨 |취소한 |변경한 )*'
            r'(?:가기로 한 |만나기로 한 |갔던 |가자고 한 |가는 |가기로 했던 )?'
            r'약속[^.!?\n]{0,40}'
        )
        if not re.fullmatch(loc_question, text):
            continue
        record = next((v for v in reversed(story.promises.values())
                       if v.target_id == location.location_id), None)
        if record is None:
            return _unknown(casual)
        status = '서로 가기로 한 뒤 취소됐' if record.status == 'CANCELLED' and record.accepted else _PROMISE_LABELS[record.status]
        return f'{location.name}에 관한 마지막 기록은 {status}' + ('어.' if casual else '어요.')
    if re.fullmatch(r'(?:우리가|우리|전에|가장 최근에|최근에)?\s*(?:실제로 |서로 |새로 )?(?:했던 |한 |정한 |잡은 |지킨 |취소한 |바꾼 |변경한 )?약속(?:이|은|을)?\s*(?:뭐였지|뭐였죠|뭐였어|뭐야|뭐가\s*있었지|뭐가\s*있었어|기억나|기억해요|기억해|있었어|있었죠)', text):
        last = next((v for v in reversed(story.promises.values()) if '지킨' not in text or v.status=='FULFILLED'), None)
        if last:
            place = next((p for p in bundle.locations if p.location_id == last.target_id), None)
            if place:
                return f'{place.name}에 관한 마지막 기록은 {_PROMISE_LABELS[last.status]}' + ('어.' if casual else '어요.')
    return _unknown(casual)


def story_recall(state, text, memories, bundle):
    """Answer recognized retrospective questions with a closed set of stored facts."""
    from app.services.final_personal import preference_recall
    direct = preference_recall(state,text)
    if direct is not None:return direct
    direct = recall(state, text, memories)
    if direct is not None:
        return direct
    discussion=state.final_story.discussion
    if (discussion.offers or discussion.role_commitments or discussion.appointments) and safe_evidence(text) and re.search(r'[?？]$|기억해요[.!]?$|뭐였죠[.!]?$',text.strip()):
        plan=state.final_story.project
        if re.search(r'역할|누가.{0,8}(?:발표|조사)|(?:발표|자료\s*조사).{0,8}누가',text) and re.search(r'기억|누가|뭐|어떻게.{0,6}(?:나눴|정했)',text):
            from app.services.final_project import role_reply
            return role_reply(plan.confirmed.roles)+'를 맡기로 했어요.' if plan.confirmed.roles else '아직 서로 확정한 역할 기록은 없어요.'
        if '주제' in text and re.search(r'기억|뭐였|뭐예|무엇|뭘로',text):
            return '과제 주제는 ‘'+plan.confirmed.topic+'’이에요.' if plan.confirmed.topic else '아직 확정한 과제 주제 기록은 없어요.'
        if re.search(r'회의|약속|만나',text) and re.search(r'몇\s*시|언제|어디|목적|기억',text) and re.search(r'기억|했죠|했지|했나요|였|지난|아까|정한|정했던|확정',text) and not re.search(r'좋을|좋아|괜찮|바꾸|변경|정할|제안',text):
            appointments=[a for a in state.final_story.discussion.appointments if a.status=='CONFIRMED']
            if len(appointments)==1:
                a=appointments[0];place=next(p.name for p in bundle.locations if p.location_id==a.location_id)
                from datetime import date,timedelta
                day=date(2026,9,2)+timedelta(days=a.day)
                clock=f'{a.minute//60:02}:{a.minute%60:02}' if a.minute is not None else {'morning':'오전','afternoon':'오후','evening':'저녁','night':'밤'}[a.time_band]
                return f'{day.month}월 {day.day}일 {clock}, {place}에서 만나기로 했어요.'
            return '지금 확인할 수 있는 확정 회의 약속은 없어요.'
    question = clean(text)
    # Leave current actions, including invitations or requests to share someone's
    # past, with the existing resolver. Generic past cues alone need a question.
    if not _RECALL_CUE.search(question):
        return None
    question_end = re.search(r'(?:기억나|기억해|기억해요|기억나니|기억해요|기억하니|기억나요|기억하나요|기억해 줄래|떠올려 봐|말해 줘|알려 줘|뭐였어|뭐였지|뭐였죠|어떤 사이야|어떤 관계야)\s*$', question)
    if not text.rstrip().endswith(('?', '？')) and not question_end:
        return None
    story = state.final_story
    relation = state.relationships[state.scene.character_id].status
    casual = relation in {'FRIENDS', 'DATING', 'ENGAGED'}
    if not safe_evidence(text) or re.search(r'하지\s*않|안\s*했|않았|없지|아니었|안 갔|못 갔', question):
        return _unknown(casual)
    completed = {e.event_id: e for e in bundle.events if state.story.event_status.get(e.event_id) == 'COMPLETED'}
    if _TRAVEL.search(question):
        return _unknown(casual)
    if _FUTURE.search(question):
        latest = next(reversed(story.future_records), {})
        if latest.get('result') == 'REVOKED':
            return '미래에 관한 합의는 철회했어.' if casual else '미래에 관한 합의는 철회했어요.'
        if latest.get('result') == 'AGREED' and story.facts.get('future_agreed'):
            for event_id in completed:
                rule = bundle.final_policy.events[event_id]
                outcome = rule.outcomes.get(state.story.event_results.get(event_id))
                if outcome and outcome.flags.get('future_agreed') and outcome.canonical_reply:
                    return outcome.canonical_reply
        return _unknown(casual)
    if _PROMISE.search(question):
        return _promise_recall(question, story, bundle, casual)
    if _RELATION.search(question):
        if _PAST_RELATION.search(question) and not re.search(r'지금|현재', question):
            past = '전에 실제로 사귄 기록이 있어' if story.ever_dated else '전에 사귄 기록은 없어'
            return past + ('요.' if not casual else '.')
        return f'지금 우리는 {_RELATION_LABELS[relation]}' + ('야.' if casual else '예요.')
    if _PROJECT.search(question) and re.search(r'우리|함께|같이|팀|내가', question):
        for event_id in completed:
            result = state.story.event_results.get(event_id)
            outcome = bundle.final_policy.events[event_id].outcomes.get(result)
            if outcome and 'project_solution' in outcome.require and story.facts.get('project_solution'):
                return '함께 발표 자료를 수정한 기록이 있어.' if casual else '함께 발표 자료를 수정한 기록이 있어요.'
    # Specific scenario events are recognized by their published titles. Report
    # only completion and do not echo an unverified account of what happened.
    for event in bundle.events:
        if event.title in question:
            if event.event_id in completed:
                return f'「{event.title}」 진행이 끝난 기록이 있어' + ('.' if casual else '요.')
            return _unknown(casual)
    if re.search(r'우리|함께|같이|둘이|기록|지난 일|과거|전에', question):
        return _unknown(casual)
    return None


def recall_action_parts(text):
    """Split explicitly separated clauses only, without turning quotes into actions."""
    if not safe_evidence(text):
        return [text]
    return [part.strip() for part in re.split(r'(?<=[.!?。？！])\s+(?:그리고\s+)?|\s+그리고\s+', text) if part.strip()]
