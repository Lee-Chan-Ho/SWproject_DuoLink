"""Validated final-story personal facts. One canonical preference map, no score rewards."""
import re
from app.schemas.final_discussion import KnownPreference
from app.services.final_evidence import grounded_clause
from app.services.final_debug import event

DOMAINS={
 'music_genre':r'음악|장르|사운드|듣|발라드|재즈|케이팝|K팝|KPOP|EDM|힙합|클래식|인디|록|락',
 'music_artist':r'가수|밴드|노래|듣|들어|아티스트',
 'music_song':r'노래|곡|듣|들어',
 'hobby':r'취미|여가|산책|사진|독서|등산|걷|수영|게임|운동|그림|요리|공예',
 'food':r'음식|먹|맛|요리|피자|파스타|커피|라테|차|김밥|떡볶이',
}


def term_present(value,text):
    if re.search(r'(?<![가-힣A-Za-z0-9])'+re.escape(value)+r'(?=$|[^가-힣A-Za-z0-9]|을|를|은|는|이|가|도|와|과|에|의|로|으로|라고|하는|하기|하면서|하며|하다|해요|찍)',text):return True
    # Nominal activity vs its actual spoken form: the complete stem is required,
    # never just a shared noun ("사진 찍기" / "사진 찍는 걸").
    if value.endswith('기') and len(value)>=3:
        stem=re.sub(r'\s+','',value[:-1]);compact=re.sub(r'\s+','',text)
        return bool(re.search(re.escape(stem)+r'(?:는|은)(?:걸|것|거|일)',compact))
    return False


def valid_fact(text,fact):
    span=grounded_clause(text,fact.evidence,negative=True)
    if not span or fact.actor!='player' or not term_present(fact.value,fact.evidence):return False
    if re.search(r'아마|일지도|할지도|잘\s*모르|좋아할\s*것|듣고\s*싶',span):return False
    if re.search(r'친구|그\s*사람|서윤|당신|너는|네가|남동생|누나|형이',span):return False
    third=re.match(r'^([가-힣A-Za-z]{2,12})(?:는|이|가)\s',span)
    if third and third[1] not in {'저','나','제','내'} and not third[1].startswith(fact.value) and not any(re.search(pattern,third[1],re.I) for pattern in DOMAINS.values()):return False
    if fact.category in {'name','major','career_goal'}:
        first=bool(re.search(r'저는|나는|제가|내가|(?<![가-힣])전\s|(?:제|내)\s*(?:이름|전공|진로)',span))
        if fact.category=='career_goal' and not first:
            # An omitted subject can inherit only a grounded first-person
            # introduction in this same request, never a private profile/history.
            first=bool(re.search(r'(?:제|내)\s*(?:이름|전공)|저는|나는',text[:text.index(fact.evidence)]) and re.fullmatch(re.escape(fact.value)+r'(?:가|이)\s*되고\s*싶(?:어요|어)[.!。]?\s*',span))
            if not first and re.search(r'저는|나는|제\s*(?:이름|전공)',text[:text.index(fact.evidence)]):
                first=bool(re.search(re.escape(fact.value)+r'(?:로|가|이)\s*(?:(?:일하고|되고)\s*싶|(?:일하|되).{0,12}(?:목표|꿈|희망))',span))
        if fact.category=='name' and fact.attitude=='DECLARE' and first:
            if re.search(r'(?:저는|나는|전|난)\s*'+re.escape(fact.value)+r'(?:이고|이에요|예요|입니다|이야)(?=\s|[.!]|$)',span):return True
        cue={'name':r'이름|라고\s*(?:해|합)|이라고','major':r'전공|학과','career_goal':r'진로|(?:되고|일하고)\s*싶|꿈|희망|목표'}[fact.category]
        return first and bool(re.search(cue,span)) and fact.attitude=='DECLARE' and not re.search(r'않|아니|취소|가짜',span)
    if not re.search(DOMAINS[fact.category],span,re.I):return False
    if re.search(r'예전만큼|덜|자주.{0,5}않|별로.{0,5}않|요즘.{0,20}않',span):return fact.attitude=='LESS'
    negative=bool(re.search(r'싫|안\s*좋아|좋아하지\s*않|선호하지\s*않|듣지\s*않|안\s*들',span))
    if fact.attitude=='DISLIKE':return negative
    if negative or fact.attitude!='LIKE':return False
    return bool(re.search(r'좋|선호|즐겨|주로|많이\s*(?:듣|들어)|자주\s*(?:듣|들어)',span))


def apply_facts(state,request,semantic):
    if not semantic:return
    f=state.final_story
    for fact in semantic.personal_facts:
        if not valid_fact(request.message,fact):
            event('memory_decision',category=fact.category,decision='rejected',reason='subject_clause_or_value');continue
        if fact.category in {'name','major','career_goal'}:
            from app.schemas.final_state import PlayerProfile
            from pydantic import ValidationError
            try:PlayerProfile.model_validate({'name':fact.value} if fact.category=='name' else {'name':'검증',fact.category:fact.value})
            except ValidationError:continue
            if f.known_profile.get(fact.category)!=fact.value:
                f.known_profile[fact.category]=fact.value;f.disclosure_sources[fact.category]=request.request_id
            event('memory_decision',category=fact.category,decision='profile_disclosed');continue
        key=fact.category+':'+re.sub(r'\s+','',fact.value).casefold()
        old=f.discussion.preferences.get(key)
        if old and old.attitude==fact.attitude:
            event('memory_decision',category=fact.category,decision='unchanged');continue
        f.discussion.preferences.pop(key,None)
        f.discussion.preferences[key]=KnownPreference(**fact.model_dump(),source_request_id=request.request_id)
        event('memory_decision',category=fact.category,decision='corrected' if old else 'stored',attitude=fact.attitude)


def preference_recall(state,text):
    if not re.search(r'제가|내가|제\s|내\s',text) or re.search(r'서윤|당신|친구|너의|네\s',text):return None
    if not re.search(r'기억|뭐였|무엇이었|뭐라고|어떤.{0,12}(?:했|였)',text):return None
    if not grounded_clause(text,text,negative=True,question=True):return None
    domain=next((key for key,pattern in [('music_artist',r'가수|밴드|아티스트'),('music_song',r'노래|곡'),('music_genre',r'음악|장르'),('hobby',r'취미'),('food',r'음식')] if re.search(pattern,text)),None)
    generic=domain is None and bool(re.search(r'취향|뭘\s*좋아',text))
    if not domain and not generic:return None
    values=[v for v in state.final_story.discussion.preferences.values() if generic or v.category==domain]
    if not values:return None
    labels={'LIKE':'좋아한다고','DISLIKE':'좋아하지 않는다고','LESS':'요즘은 덜 즐긴다고'}
    return '직접 말해 준 내용은 '+', '.join(v.value+' '+labels[v.attitude] for v in values[-5:])+' 한 것이에요.'


def social_grounded(state,text,semantic,history):
    term=semantic.social if semantic else None
    if not term:return None
    # Selected low-risk scene evidence is checked once. This capability cannot
    # be supplied by a model; Director rules still authorize every effect.
    from app.services.final_progression import verified_work
    if term.kind=='solve_problem_together' and verified_work(state,text,semantic):return term.kind
    negative=term.kind in {'mild_rudeness','insult','selfish_behavior','ignore_concern'}
    span=grounded_clause(text,term.evidence,negative=negative)
    if not span:return None
    if not negative and re.search(r'않|싫|아니|안\s',span):return None
    if term.kind=='solve_problem_together':
        if state.story.active_event_id!='event_04_project_crisis':return None
        from app.services.final_progression import work_acceptance
        if work_acceptance(state,text,history):return term.kind
        if re.search(r'내일|나중에|할\s*(?:예정|계획)',span):return None
        if not re.search(r'자료|디자인|표지|발표|문서|글씨|내용|사진|배치|항목|글꼴',span):return None
        if not re.search(r'같이|함께|우리|제가|내가',span):return None
        if not re.search(r'수정|고치|고쳐|고쳤|보완|바꾸|정리|해결|손보|손봐|손본|손봤|맞추|맞췄|맞춘|나란히\s*놓|붙였',span):return None
        return term.kind
    if term.kind=='share_interest':
        if not term.topic or not term_present(term.topic,span) or not re.search(r'저도|나도|우리|같이|공통',span):return None
        if not re.search(r'좋|즐|관심|함께|공통',span):return None
        recent=[m for m in history[-6:] if m.speaker=='CHARACTER']
        if not term.character_evidence or not any(term.character_evidence in m.content and term_present(term.topic,term.character_evidence) for m in recent):return None
        if not grounded_clause(term.character_evidence,term.character_evidence):return None
        return term.kind
    cues={'compliment':r'배려|친절|멋|잘하|고마|다정|훌륭',
          'listen_to_concern':r'듣|들어|말해\s*줘|힘들었|속상|마음',
          'respect_opinion':r'존중|이해|네\s*뜻|의견',
          'mild_rudeness':r'귀찮|시끄러|닥쳐',
          'insult':r'멍청|최악|바보',
          'selfish_behavior':r'무조건.{0,16}내|내\s*말만|내\s*일정만',
          'ignore_concern':r'고민.{0,10}(?:관심\s*없|상관\s*없)'}
    if term.kind not in cues or not re.search(cues[term.kind],span):return None
    if not re.search(r'서윤|당신|너|네\s|네가',span):return None
    return term.kind
