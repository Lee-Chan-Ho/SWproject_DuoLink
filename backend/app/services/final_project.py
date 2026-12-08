"""Session-local project discussion and server-verified agreements."""
import re
from dataclasses import dataclass, field

from app.schemas.final_state import ProjectActor, ProjectTask
from app.services.action_resolver import clean
from app.services.final_language import safe_evidence

TEAM_EVENT = 'event_02_team_agreement'
PREP_EVENT = 'event_03_first_project'
TASKS: dict[ProjectTask, str] = {
    'research': '자료 조사', 'presentation': '발표', 'design': '디자인', 'writing': '글 정리',
}
TASK_PATTERN = {
    'research': r'자료(?:를|는)?\s*(?:(?:함께|같이)\s*)?(?:조사|찾|수집|정리)|조사',
    'presentation': r'발표',
    'design': r'디자인|표지',
    'writing': r'글\s*정리|원고\s*(?:작성|정리)',
}
ACTOR = re.compile(
    r'(?P<player>저는|제가|나는|내가|저한테는|제\s*쪽은)|'
    r'(?P<character>(?:한서윤|서윤)(?:\s*씨)?(?:가|는|이)(?=\s|$))|'
    r'(?P<shared>(?:같이|함께|둘이|공동으로)(?=\s|$))'
)
ASSIGN = re.compile(r'맡|담당|진행|준비|할게|하죠|해요|합시다|하면|하고|하는|하고\s*싶')
BLOCK = re.compile(r'(?:^|\s)(?:안|못)\s|않|싫|거절|만약|라면|다면|라고\s*(?:했|말)|대신이라는')
DECLINE = re.compile(r'(?:아니요|싫어요|그건\s*싫어요|다시\s*정해요|아직\s*정하지\s*말아요)')
ACCEPT = re.compile(r'(?:네[, ]*)?(?:좋아요|그렇게\s*해요|그걸로\s*해요|그렇게\s*하죠|동의해요)')
FIRM = re.compile(r'합시다|하죠|맡을게|맡겠습니다|담당할게|정해요|하기로\s*해요|하면\s*될\s*(?:것|거)\s*같')
TOPIC = re.compile(
    r'(?P<value>[가-힣A-Za-z0-9][가-힣A-Za-z0-9 \-]{1,63}?)\s*'
    r'(?:을|를|이|가|은|는)?\s*'
    r'(?P<ending>(?:주제로|주제라고)\s*(?:정하|정할|진행하|진행할|삼|해|가|합시다)|'
    r'좋을\s*(?:것|거)\s*같|(?:으로|로)\s*(?:합시다|하죠|해요|정해요))'
)


@dataclass
class ProjectInput:
    roles: dict[ProjectActor, ProjectTask] = field(default_factory=dict)
    topic: str | None = None
    firm: bool = False
    accept: tuple[str, ...] = ()
    decline: bool = False


def role_evidence(text, *, character_speaking=False):
    """Map grounded actor–task clauses to roles, preserving perspective."""
    result = {}
    for sentence in re.split(r'[.!?,。！，？]+', text):
        if BLOCK.search(sentence) or not ASSIGN.search(sentence):
            continue
        # A profession/major is not an assignment in the current team project.
        if re.search(r'졸업|직업|진로|취업|전공|디자이너|개발자|꿈',sentence) and not re.search(r'(?:이번|조별|팀|과제|프로젝트).*(?:담당|맡|역할)',sentence):
            continue
        # Participating in a presentation is not renegotiating project jobs.
        if re.search(r'발표할\s*때|발표\s*중|설명을?\s*(?:이어|시작|마치)',sentence) and not re.search(r'담당|맡|역할|분담',sentence):
            continue
        # Explaining a design/research topic is presentation content, not a
        # reassignment to the design/research job named inside that content.
        if re.search(r'설명(?:할|하|해)|보여\s*(?:줄|주|드)',sentence) and not re.search(r'담당|맡|역할|분담',sentence):
            continue
        actors = list(ACTOR.finditer(sentence))
        for index, match in enumerate(actors):
            owner = match.lastgroup
            if character_speaking:
                owner = {'player': 'character', 'character': 'player', 'shared':'shared'}[owner]
            end = actors[index+1].start() if index+1 < len(actors) else len(sentence)
            clause = sentence[match.end():end]
            if owner == 'shared' and not any(re.search(pattern, clause) for pattern in TASK_PATTERN.values()):
                clause = sentence[:match.start()]
            tasks = [name for name, pattern in TASK_PATTERN.items() if re.search(pattern, clause)]
            if len(tasks) != 1 and len(actors) == 1:
                tasks = [name for name, pattern in TASK_PATTERN.items() if re.search(pattern, sentence)]
            if len(tasks) == 1:
                if owner=='shared' and tasks[0]=='presentation' and not re.search(r'담당|맡|역할|분담|준비|자료|정리',sentence):continue
                result[owner] = tasks[0]
        if character_speaking:
            for match in re.finditer(r'(?:상대|플레이어|(?:[가-힣]{2,8})\s*(?:씨|님))(?:는|가)\s*([^,.!?]+)', sentence):
                tasks = [name for name, pattern in TASK_PATTERN.items() if re.search(pattern, match[1])]
                if len(tasks) == 1:
                    result['player'] = tasks[0]
    return result


def project_input(state, text, history):
    if state.final_story.chapter > 2 or state.story.ending_id or not safe_evidence(text):
        return ProjectInput()
    phrase = clean(text)
    plan = state.final_story.project
    if plan.proposed_roles or plan.proposed_topic:
        if DECLINE.fullmatch(phrase):
            return ProjectInput(decline=True)
        recent = history[-1] if history else None
        if not state.pending_actions and ACCEPT.fullmatch(phrase) and recent and recent.speaker == 'CHARACTER':
            accepted = tuple(field for field, candidate, source in (
                ('roles', plan.proposed_roles, plan.roles_proposal_source),
                ('topic', plan.proposed_topic, plan.topic_proposal_source),
            ) if candidate and recent.turn_id == source)
            return ProjectInput(accept=accepted)
    clauses = [part.strip() for part in re.split(r'[.!?。！？\n]+', text) if part.strip()]
    roles = role_evidence(text) if not re.search(r'누가|어떤\s*역할|맡을까요|담당할까요',text) else {}
    topic = None
    topic_context = '주제' in text or bool(plan.proposed_topic) or any(
        '주제' in item.content for item in history[-4:] if item.speaker == 'PLAYER'
    )
    if topic_context:
        for clause in clauses:
            if BLOCK.search(clause):
                continue
            fragment = re.split(r'(?:그리고|주제(?:는|가|를)|아까\s*정했던)\s*', clause)[-1]
            fragment = re.sub(r'^(?:음+|그럼|그러면|좋아요|저는|제\s*생각에는)\s+', '', fragment)
            match = TOPIC.match(fragment.strip())
            if match:
                value = match['value'].strip()
                if len(value) >= 2 and value not in {'그걸', '그것', '이걸', '뭐', '어떤 것'}:
                    topic = value
    return ProjectInput(roles=roles, topic=topic, firm=bool(FIRM.search(text)))


def plan_context(state):
    return state.final_story.project.model_dump(
        exclude={'roles_proposal_source', 'topic_proposal_source'}, exclude_defaults=True,
    )


def topic_key(value):
    return re.sub(r'\s+', '', value or '')


def update_project(state, evidence, proposal, request_id):
    """Return confirmed fields. A model's words never modify this record."""
    plan = state.final_story.project
    if evidence.decline:
        plan.proposed_roles.clear()
        plan.proposed_topic = None
        return set()
    if proposal.character_reaction == 'DECLINE':
        if evidence.roles:
            plan.proposed_roles.clear()
        if evidence.topic:
            plan.proposed_topic = None
        return set()
    previous_topic = plan.proposed_topic
    if evidence.roles:
        plan.proposed_roles = {**plan.confirmed.roles, **plan.proposed_roles, **evidence.roles}
        if evidence.roles.get('shared') == plan.proposed_roles.get('player') and 'player' not in evidence.roles:
            plan.proposed_roles.pop('player', None)
        plan.roles_proposal_source = request_id
    if evidence.topic:
        plan.proposed_topic = (previous_topic if topic_key(previous_topic) == topic_key(evidence.topic)
                               else evidence.topic)
        plan.topic_proposal_source = request_id
    confirmed = set()
    if proposal.character_reaction != 'ACCEPT':
        return confirmed
    complete_roles = len(plan.proposed_roles) >= 2 and len(set(plan.proposed_roles.values())) >= 2
    if complete_roles and ('roles' in evidence.accept or evidence.roles and evidence.firm):
        plan.confirmed.roles = plan.proposed_roles
        plan.confirmed.roles_source = request_id
        plan.proposed_roles = {}
        confirmed.add('roles')
    if plan.proposed_topic and ('topic' in evidence.accept or evidence.topic and (
        evidence.firm or topic_key(previous_topic) == topic_key(evidence.topic)
    )):
        plan.confirmed.topic = plan.proposed_topic
        plan.confirmed.topic_source = request_id
        plan.proposed_topic = None
        confirmed.add('topic')
    return confirmed


def role_reply(roles):
    subject = {'player':'그쪽은', 'character':'저는', 'shared':'둘이 함께'}
    return ', '.join(f'{subject[key]} {TASKS[roles[key]]}' for key in ('player','character','shared') if key in roles)


def project_reply_valid(state, reply):
    plan = state.final_story.project
    roles = {**plan.confirmed.roles, **plan.proposed_roles}
    if plan.confirmed.roles and re.search(r'(?:발표|역할|자료\s*조사).{0,16}(?:어떻게\s*나눌|다시\s*나눌|누가\s*맡|누가\s*담당)',reply):
        return False
    if plan.confirmed.topic and re.search(r'주제\s*후보|(?:새로운|다른|어떤)\s*주제.{0,16}(?:생각해|정할|준비해)',reply):
        return False
    appointments=[a for a in state.final_story.discussion.appointments if a.status=='CONFIRMED' and a.day is not None and a.day>=state.final_story.day]
    if appointments and re.search(r'(?:회의|약속).{0,12}(?:언제|몇\s*시|어디).{0,12}(?:괜찮|정할|만날)',reply):
        return False
    if roles and re.search(r'(?:한서윤|서윤)(?:이|이가|은|이가|씨가|는)\s*[^.!?]{0,16}(?:맡|담당|진행)', reply):
        return False
    assignments = role_evidence(reply, character_speaking=True)
    if roles and any(actor in roles and roles[actor] != task for actor, task in assignments.items()):
        return False
    if ('character' not in roles and roles.get('player') == assignments.get('character')
            and assignments.get('character') is not None):
        return False
    if roles and re.search(r'(?:발표|역할|자료\s*조사).{0,14}(?:누가|누구|다시\s*정|뭘\s*맡)|(?:누가|어떤\s*역할).{0,14}(?:맡|담당|발표)', reply):
        return False
    if plan.confirmed.topic and re.search(r'주제(?:가|는|를|부터)?\s*(?:뭐|무엇|다시\s*정|정해\s*볼|정할까|어떤\s*걸로)', reply):
        return False
    topic_claims = re.findall(r'주제는\s*[‘“"]([^’”"]+)[’”"]', reply)
    if topic_claims and plan.confirmed.topic and any(
        topic_key(topic) != topic_key(plan.confirmed.topic) for topic in topic_claims
    ):
        return False
    if plan.proposed_topic and not plan.confirmed.topic and re.search(r'주제.{0,24}(?:정했|정해졌|확정했)', reply):
        return False
    return True


def project_clarification(state, evidence):
    if evidence.roles.get('player') and not state.final_story.project.confirmed.roles:
        return f'{TASKS[evidence.roles["player"]]} 쪽을 맡고 싶으시군요. 나머지 역할도 같이 정해 볼까요?'
    if evidence.topic and state.final_story.project.proposed_topic and not state.final_story.project.confirmed.topic:
        return f'‘{state.final_story.project.proposed_topic}’을 과제 주제 후보로 이야기해 봐요.'
    return None


def project_summary(state, confirmed):
    agreement = state.final_story.project.confirmed
    lines = []
    if 'roles' in confirmed:
        lines.append(role_reply(agreement.roles) + '로 정해요.')
    if 'topic' in confirmed:
        lines.append(f'‘{agreement.topic}’, 이걸 과제 주제로 정해요.')
    return ' '.join(lines)
