"""Scene guidance and presentation checks for the final story."""
from collections import deque
import re

from app.services.action_resolver import clean
from app.services.dialogue_quality import quoted_parts, repeats_recent
from app.services.final_language import safe_evidence


EVENT_HINTS = {
    'event_01_first_meeting': (
        '저도 이번 교양 수업 3조예요. 편하게 인사해 주세요.',
        '이번 수업 같이 듣는 분이군요. 만나서 반가워요.',
    ),
    'event_02_team_agreement': (
        '수업 끝나고 이야기해도 좋아요. 자료 조사랑 발표 중에 어떤 걸 맡고 싶으세요?',
        '둘이 준비할 일을 나눠 볼까요? 저는 자료와 발표 중 어느 쪽이든 괜찮아요.',
    ),
    'event_03_first_project': (
        '과제에 담을 내용을 먼저 골라 볼까요? 각자 찾은 자료를 비교해 봐도 좋아요.',
        '어떤 방향이라면 조사할 자료를 찾기 쉬울까요? 생각나는 게 있으면 들려주세요.',
    ),
    'event_04_project_crisis': (
        '발표 자료의 디자인이 잘 안 맞아요. 어느 부분부터 같이 손보면 좋겠어요?',
        '표지부터 다시 볼까요, 아니면 읽기 어려운 부분을 먼저 손볼까요?',
    ),
    'event_05_presentation': (
        '이제 발표 차례예요. 준비한 내용 중 어떤 것부터 보여 주고 싶으세요?',
        '발표는 어떻게 됐어요? 준비한 게 잘 전달됐는지 궁금해요.',
    ),
    'event_06_personal_meeting': ('과제 말고 편하게 만나는 건 어때요? 각자 하고 싶은 일이 있으면 얘기해요.',),
    'event_07_feelings': ('오늘 같이 있으면서 어떤 기분이었어요? 편한 만큼만 말해 주세요.',),
    'event_08_confession': ('요즘 같이 보내는 시간이 소중해요. 우리가 어떤 사이면 편할지 이야기해도 좋아요.',),
    'event_09_job_offer': ('지원했던 디자인 회사에서 소식이 왔어요. 지금 잠깐 들어줄 수 있어요?',),
    'event_10_future_plans': ('졸업 뒤엔 각자 하고 싶은 일이 다를 수 있겠죠. 어떤 계획을 생각하고 있어요?',),
    'event_11_relationship_crisis': ('무엇이 힘들었는지 듣고 싶어요. 각자 지킬 수 있는 것부터 이야기해 볼까요?',),
    'event_12_graduation': ('오늘 졸업식이네요. 여기까지 오면서 어떤 일이 가장 기억나요?',),
    'event_13_last_campus': ('처음 만난 날이 생각나요. 학교에서 기억에 남는 곳이나 순간이 있어요?',),
    'event_14_after_graduation': ('이제 생활이 달라지겠네요. 서로 어떤 식으로 지내면 편할까요?',),
    'event_15_new_life': ('회사와 학교는 하루가 많이 다르네요. 요즘 어떻게 지내요?',),
    'event_16_anniversary': ('우리가 처음 만났을 때가 생각나요. 함께 지낸 날 중 어떤 날이 가장 좋았어요?',),
    'event_17_shared_future': ('앞으로 어떤 삶을 살고 싶은지 듣고 싶어요. 생각이 다르면 그 얘기도 해요.',),
    'event_18_proposal': ('앞으로의 일을 생각하면 설레기도 하고 신중해지기도 해요. 지금 마음은 어때요?',),
}
SCENE_REQUEST = re.compile(
    r'(?:그럼\s*)?(?:다음\s*(?:장면|챕터|일정)(?:으로|로)?\s*(?:넘어가|넘어가요|'
    r'넘어간다|넘어갈까요|진행해요|진행할까요)|(?:이제\s*)?다음(?:엔|에는)\s*뭐\s*(?:해요|할까요))'
)
MOTION = re.compile(
    r'(?:에|으로|로)?\s*(?:(?:지금|바로|같이|함께)\s*){0,3}'
    r'(?:가요|가자|갈래|갈까|가\s*볼|가서|가면|오면|올래|올까|오실래|오세요|출발|이동)'
)
ARRIVAL = re.compile(r'(?:에|으로|로)?\s*(?:벌써\s*|이미\s*)?(?:도착|와\s*있|왔어요|왔어|왔네|옮겼)')
PREFERENCE = re.compile(r'바닐라\s*(?:라[테떼])')


def scene_requested(text):
    return safe_evidence(text) and bool(SCENE_REQUEST.fullmatch(clean(text).strip('() ')))


def travel_choices(state, bundle):
    here = next(place for place in bundle.locations if place.location_id == state.scene.location_id)
    rules = bundle.final_policy.places
    return [
        place for place in bundle.locations
        if place.location_id in here.neighbors
        and rules[place.location_id].mode == 'together'
        and state.final_story.chapter in rules[place.location_id].chapters
    ]


def event_route(state,bundle,event,target=None):
    """The current event's legal physical route. Information, never permission."""
    current=state.scene.location_id
    if not event:return []
    goals={target} if target in event.allowed_locations else set(event.allowed_locations) if target is None else set()
    if not goals or current in goals:return []
    places={p.location_id:p for p in bundle.locations};rules=bundle.final_policy.places
    queue=deque((p.location_id,[p]) for p in travel_choices(state,bundle) if rules[p.location_id].mode=='together')
    seen={current,*[spot for spot,_ in queue]}
    while queue:
        spot,path=queue.popleft()
        if spot in goals:return path
        for neighbor in places[spot].neighbors:
            if neighbor not in seen and rules[neighbor].mode=='together' and state.final_story.chapter in rules[neighbor].chapters:
                seen.add(neighbor);queue.append((neighbor,path+[places[neighbor]]))
    return []


def next_event_hop(state,bundle,event):
    route=event_route(state,bundle,event)
    return route[0] if route else None


def route_description(state,bundle,event,target=None):
    route=event_route(state,bundle,event,target)
    if not route:return None
    if len(route)==1:return route[0].name+' 방향으로 이어지는 길이 있다.'
    return ', '.join(p.name for p in route[:-1])+' 쪽을 거치면 '+route[-1].name+'에 갈 수 있다.'


def route_answer(state,bundle,text):
    # Pure navigation queries can read authored world facts directly. Mixed
    # actions still use the model/Resolver/Director path; never drop an action.
    event=next((e for e in bundle.events if e.event_id==state.story.active_event_id),None)
    if not event or not safe_evidence(text):return None
    if not re.search(r'어떻게\s*가|가는\s*길|경로|어느\s*길|어디.{0,12}거쳐',text):return None
    if re.search(r'갈래|갈까|가실래|가\s*볼래|가\s*볼까|갑시|갑니다|가겠|가죠|가자|같이\s*가요|출발|이동|맡|마쳤|끝냈|했어요|하자|할게|갈게|합시다|사귀|고백|청혼|프로포즈|결혼|연애|이별|미래|화해|헤어|약속|내일|나중|저는|나는|취향|취미|좋아해|전공|진로|이름|꿈|오전|오후|[0-9]\s*시',text):return None
    goals=[p for p in bundle.locations if p.location_id in event.allowed_locations and p.name in text]
    if len(goals)!=1:return None
    if any(p.name in text and p.location_id not in {state.scene.location_id,goals[0].location_id} for p in bundle.locations):return None
    description=route_description(state,bundle,event,goals[0].location_id)
    return description.replace('있다.','있어요.') if description else None


def scene_context(state, bundle):
    event = next((event for event in bundle.events if event.event_id == state.story.active_event_id), None)
    nearby = travel_choices(state, bundle)
    pending = next(iter(state.pending_actions), None)
    hop = next_event_hop(state, bundle, event)
    return {
        'can_suggest': [] if pending else [place.name for place in nearby],
        'next_stop': hop.name if hop and not pending else None,
        'route_names':[p.name for p in event_route(state,bundle,event)],
        'needed_here': event is None or state.scene.location_id in event.allowed_locations,
        'scene_changed_only_by_server': True,
        'settled_roles': dict(state.final_story.project.confirmed.roles),
        'settled_topic': state.final_story.project.confirmed.topic,
        'do_not_repeat_settled_questions': True,
        'progress': progress_context(state,bundle),
    }


def progress_context(state,bundle):
    event=next((e for e in bundle.events if e.event_id==state.story.active_event_id),None)
    if not event:return dict(ended=bool(state.story.ending_id),missing=[])
    rule=bundle.final_policy.events[event.event_id];done={k for k,v in state.story.event_status.items() if v=='COMPLETED'}
    missing=[]
    if state.scene.location_id not in event.allowed_locations:missing.append('현재 장소에서는 이 사건을 완료할 수 없음')
    missing.extend('선행 사건 미완료' for k in event.prerequisites if k not in done)
    outcome=rule.outcomes[rule.positive]
    missing.extend('검증된 '+k+' 기록 필요' for k in outcome.require if not state.final_story.facts.get(k))
    hop=next_event_hop(state,bundle,event)
    from app.services.final_progression import context as work_context
    work=work_context(state,bundle)
    return dict(current_event=event.title,missing=missing,completed=sorted(done),next_place=hop.name if hop else None,
                scene_work=work,
                situation=event_situation(state,event,bundle),
                conversation_stalled=state.final_story.turn_index-state.final_story.discussion.event_started_turn>=4,
                current_activity=EVENT_HINTS.get(event.event_id,('편한 이야기를 이어가요.',))[0],
                available_places=[p.name for p in travel_choices(state,bundle)],
                waiting_movement=bool(state.pending_actions),allow_free_chat=True,
                suggestion_policy='업무 마무리·휴식·진행 질문 때 부족한 조건과 가능한 다음 활동을 자연스럽게 제안한다. 거절하면 일상 대화를 계속한다. 사건 완료나 이동을 대사로 확정하지 않는다.')


def event_situation(state,event,bundle=None):
    if event is None:return None
    def situated(text):
        if bundle is not None and state.scene.location_id not in event.allowed_locations:
            names=[p.name for p in bundle.locations if p.location_id in event.allowed_locations]
            text+=' 이 활동은 '+', '.join(names)+'에서 이어갈 수 있다.'
            route=route_description(state,bundle,event)
            if route:text+=' '+route
            text+=' 이동은 따로 합의하고 출발한다.'
        return text
    from app.services.final_progression import SCENES
    if event.event_id in SCENES:
        record=state.final_story.progression.get(event.event_id)
        if event.event_id=='event_06_personal_meeting' and state.final_story.facts.get('personal_meeting') and state.scene.location_id in event.allowed_locations and not state.final_story.remote:
            return situated('과제 이후 개인적으로 함께 만난 현재 장면이다. 처음 초대하는 상황으로 되돌리지 않는다. 지금 함께 보내는 시간과 서로의 느낌을 자연스럽게 나누고, 미래의 만남 제안은 현재 경험과 구분한다. 다른 이야기를 나누거나 만남을 보류할 자유도 있다.')
        if event.event_id=='event_04_project_crisis' and state.final_story.facts.get('project_solution'):
            return situated('공동으로 수정한 기록이 있다. 수정안을 함께 확인하고 발표 준비를 마무리할 수 있다. 잠시 쉬거나 다른 이야기를 해도 괜찮다.')
        if event.event_id=='event_05_presentation' and record and record.phase=='PERFORMING':
            if state.scene.location_id not in event.allowed_locations:
                return situated('발표에 참여한 기록이 있다. 지금은 발표 장소를 벗어나 있으며, 강의실에서 이어갈 수 있다.')
            if record.deferred:
                return '진행하던 발표를 잠시 쉬어 가고 있다. 원할 때 설명과 결과 확인을 이어갈 수 있다.'
            return '발표가 진행 중이다. 준비한 자료를 설명하거나 질문에 답한 뒤 함께 결과를 확인할 수 있다.'
        if event.event_id!='event_03_first_project':return situated(SCENES[event.event_id][0]+' 지금 대화를 계속하거나 제안을 보류해도 괜찮다.')
    topic=state.final_story.project.confirmed.topic
    if event.event_id=='event_03_first_project' and topic:
        return situated(f'과제 주제는 ‘{topic}’로 정했다. 이제 관련 사례와 자료의 구체적인 준비 방향을 논의한다.')
    if event.event_id=='event_02_team_agreement' and state.final_story.project.proposed_roles:
        return '이미 이야기한 역할 희망과 제안을 바탕으로 남은 담당을 협의한다. 확정한 내용은 다시 묻지 않는다.'
    return situated(event.description)


def project_answer(state, text):
    if not safe_evidence(text) or state.final_story.chapter > 2:
        return None
    from app.services.final_evidence import clauses
    text=' '.join(part for part in clauses(text) if re.search(r'[?？]|어떤|뭐|무엇|누구|누가|어디|몇\s*명|궁금|알려',part))
    if not text:return None
    if re.search(r'(?:팀원|같은\s*(?:팀|조)|3조).*(?:둘|몇\s*명|맞|아닌|인가|인가요)', text):
        return '네, 저랑 같은 교양 수업 3조예요. 다른 팀원 정보는 아직 확인하지 못했어요.'
    if state.final_story.project.confirmed.roles and re.search(r'(?:역할|발표|자료\s*조사).{0,12}(?:누가|누구)', text):
        from app.services.final_project import role_reply
        return role_reply(state.final_story.project.confirmed.roles) + '를 맡기로 했어요.'
    topic = state.final_story.project.confirmed.topic
    if topic and re.search(r'흐름|순서|구성|어디서부터', text) and re.search(
        r'논의|진행|발표|준비|잡|정리|시작',text
    ):
        return (f'‘{topic}’ 안에서 다룰 사례부터 골라요. '
                '자료를 모은 다음 사례와 공통점을 어떤 순서로 보여 줄지 얘기해 보면 좋겠어요.')
    if re.search(r'(?:과제|프로젝트|발표)\s*(?:의\s*)?주제.{0,12}(?:뭐|무엇|정했|정해졌)', text):
        if topic:
            return f'과제 주제는 ‘{topic}’이에요. 이 주제로 어떤 자료부터 살펴볼까요?'
        if state.story.event_status.get('event_03_first_project') == 'COMPLETED':
            return '과제 방향은 함께 정했어요. 어떤 주제였는지는 지금 확인할 수 있는 기록에 없어요.'
        return '과제 주제는 아직 정해지지 않았어요. 서로 생각해 온 아이디어부터 비교해 볼까요?'
    return None


def scene_hint(state, bundle, history):
    event = next((event for event in bundle.events if event.event_id == state.story.active_event_id), None)
    if event is None:
        return None
    if state.scene.location_id not in event.allowed_locations:
        meetings=[a for a in state.final_story.discussion.appointments if a.status=='CONFIRMED' and a.day is not None and a.day>=state.final_story.day and a.location_id in event.allowed_locations]
        if len(meetings)==1:
            place=next(p.name for p in bundle.locations if p.location_id==meetings[0].location_id)
            return f'{place}에서 만날 약속은 정했어요. 약속한 시간에 준비한 이야기를 이어가요.'
        # Show only an actual permitted next hop; never narrate travel in advance.
        target = next_event_hop(state, bundle, event)
        if target is None:
            return None
        pending = next(iter(state.pending_actions), None)
        if pending:
            if pending.target_id != target.location_id:
                return None
            if pending.status == 'ACCEPTED':
                return f'{target.name}에서 이어서 이야기할 수 있어요. 준비되면 출발해요.'
            return f'{target.name}에 같이 갈지 먼저 정해 볼까요?'
        if target.location_id not in event.allowed_locations:
            return f'{target.name} 쪽을 먼저 지나야 해요. 어디로 갈지 먼저 정해 볼까요?'
        return f'{target.name}에서 이어서 이야기할 수 있어요. 어디가 편한지 먼저 정할까요?'
    choices = EVENT_HINTS.get(event.event_id, ())
    if event.event_id == 'event_02_team_agreement' and (
        state.final_story.project.proposed_roles or state.final_story.project.confirmed.roles
    ):
        return None
    recent = [message.content for message in history[-6:] if message.speaker == 'CHARACTER']
    return next((line for line in choices if not any(line in old for old in recent)
                 and not repeats_recent(line, history)), None)


def scene_reply_valid(reply, state, bundle, decision, history, latest):
    if re.search(r'왜.{0,24}이동.{0,16}반영|이동이?\s*(?:반영|대기)|(?:시스템|내부)\s*오류',reply):return False
    plain = ' '.join(quoted_parts(reply)[::2])
    if re.search(r'(?:다음\s*(?:장면|챕터)(?:으로|로)?\s*(?:넘어가겠|넘어갔|전환했|건너뛰)|오늘 수업은 여기까지)', plain):
        return False
    recent = [message.content for message in history[-6:] if message.speaker == 'CHARACTER']
    recent_kinds = (
        r'(?:저는|나는)\s*(?:한서윤|서윤이)(?:이에요|예요|야|라고)',
        r'과제.{0,8}(?:논의|의논|이야기).{0,8}(?:할까요|하자|하러|해요)',
        PREFERENCE.pattern,
    )
    if any(re.search(kind, plain) and not re.search(kind, latest)
           and any(re.search(kind, old) for old in recent) for kind in recent_kinds):
        return False
    if state.final_story.remote and re.search(r'(?:내|제|네)\s*옆에|같은 공간에|눈앞에|같은 방에|직접 와서', plain):
        return False
    pending = next(iter(state.pending_actions), None)
    if re.search(r'(?:^|[.!?]\s*)(?:(?:그럼|이제|벌써|이미|방금|우리)\s*){0,3}(?:도착했|이동했|다 왔)', plain):
        if not (decision.get('approved') and decision.get('action') == 'MOVE'):
            return False
    if re.search(r'(?:^|[.!?]\s*)(?:(?:그럼|이제|지금|바로|함께|같이)\s*){0,3}출발(?:해요|하자|할까요)', plain):
        if not pending or pending.status != 'ACCEPTED':
            return False
    allowed = {place.location_id for place in travel_choices(state, bundle)}
    for place in bundle.locations:
        for match in re.finditer(re.escape(place.name), plain):
            tail = plain[match.end():]
            is_current = place.location_id == state.scene.location_id
            if ARRIVAL.match(tail) and (not is_current or state.final_story.remote):
                return False
            plan = MOTION.match(tail) or re.match(
                r'(?:에서|에)\s*(?:(?:같이|함께|먼저|계속|잠깐)\s*){0,3}(?:만날까|만나요|앉|볼까|계속할까|'
                r'(?:과제|이야기|얘기|대화|논의|의논).{0,14}(?:할까요|할래요|하면|해요|하자))', tail)
            # A calendar meeting is not a present movement pending. Validate
            # the actual saved slots before exempting future meeting wording.
            from app.services.final_discussion import relative_day,clock_minute
            offset=relative_day(plain);minute=clock_minute(plain)
            calendar=[a for a in state.final_story.discussion.appointments if a.location_id==place.location_id and a.status in {'PROPOSED','ACCEPTED','CONFIRMED'} and (offset is None or a.day==state.final_story.day+offset) and (minute is None or a.minute==minute)]
            if re.search(r'만나|만날|봬|보기로|약속',tail) and (offset is not None or minute is not None):
                if not calendar:return False
                if re.search(r'만나기로|보기로|약속했',tail) and not any(a.status=='CONFIRMED' for a in calendar):return False
                if re.search(r'만나요|봬요',tail) and '?' not in plain and not any(a.status=='CONFIRMED' for a in calendar):return False
                continue
            # A directional particle names a destination even when the
            # model conjugates the movement verb in an unseen way.
            if re.match(r'(?:으로|로)(?![가-힣])', tail):
                plan = True
            if place.location_id not in allowed and re.match(
                r'(?:에서|에)\s*[^.!?。？！]{0,48}(?:[?？]|될까요|을까요|어때요)', tail
            ):
                plan = True
            if plan and not is_current and (place.location_id not in allowed or not pending
                                            or pending.target_id != place.location_id):
                return False
            if is_current and MOTION.match(tail):
                return False
            if re.match(r'(?:에|에서)?\s*(?:같이\s*)?(?:보기로\s*했|만나기로\s*했|약속했|기다릴게)', tail):
                if not pending or pending.target_id != place.location_id or pending.status != 'ACCEPTED':
                    return False
    active = state.story.active_event_id
    if active == 'event_02_team_agreement' and re.search(r'(?:역할|분담).{0,12}(?:정했|나눴|정해졌|됐|되었|되어)', plain):
        return False
    if (state.story.event_status.get('event_02_team_agreement') == 'COMPLETED'
            and re.search(r'역할.{0,10}(?:다시\s*정하|나눠\s*볼까요|정할까요)', plain)):
        return False
    if (active == 'event_04_project_crisis'
            and not state.final_story.facts.get('project_solution')
            and re.search(r'(?:자료|문제).{0,12}(?:수정했|고쳤|해결됐|해결했)', plain)):
        return False
    if active == 'event_05_presentation' and re.search(r'발표(?!\s*(?:준비|자료)).{0,8}(?:끝났|끝냈|마쳤|마무리했)', plain):
        return False
    relationship = state.relationships[state.scene.character_id].status
    if relationship not in {'DATING', 'ENGAGED'} and re.search(r'(?:우린|우리는|우리 둘은)\s*(?:이미\s*)?(?:연인이|사귀고 있)', plain):
        return False
    return True
