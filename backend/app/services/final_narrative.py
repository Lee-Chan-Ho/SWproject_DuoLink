import re
from app.services.action_resolver import clean
from app.services.final_language import safe_evidence
MEANINGS={
'event_01_first_meeting':r'(?:안녕|반가워|처음 뵙|같은 조|같은 팀).*(?:하세요|워요|네요|이에요|예요|입니다|맞죠|맞나요|뵙겠습니다)',
'event_02_team_agreement':r'(?:우리|같이|함께|제가|내가|역할|담당).*(?:팀|프로젝트|과제|자료|발표|역할).*(?:하자|해요|할게|맡|나누|분담|진행)',
'event_03_first_project':r'(?:자료|과제|프로젝트|역할).*(?:조사|준비|정리|분담|모아).*(?:했|완료|함께|같이|하자|해요)',
'event_04_project_crisis':r'(?:자료|과제|발표|프로젝트).*(?:함께|같이).*(?:수정|고치|보완|해결).*(?:했|끝|완료)',
'event_05_presentation':r'(?:우리|함께|같이|팀).*(?:발표).*(?:마쳤|끝냈|완료했|잘했|수고했)',
'event_06_personal_meeting':r'(?:오늘|같이|함께|둘이).*(?:만나|만남|시간|데이트).*(?:즐거웠|좋았|보냈|즐기|이야기)',
'event_07_feelings':r'(?:서로|우리|제|내|너).*(?:마음|감정).*(?:이야기|얘기|솔직|나누|알게)',
'event_09_job_offer':r'(?:취업|합격|회사|진로).*(?:소식|얘기|이야기|축하|들려|듣고)',
'event_10_future_plans':r'(?:네|너|서윤|우리).*(?:진로|미래|직장|선택).*(?:존중|응원|지지)',
'event_11_relationship_crisis':r'(?:서로|네|너|우리).*(?:진로|생각|선택|고민).*(?:존중|응원|지지|합의)',
'event_12_graduation':r'(?:우리|함께|같이|오늘).*(?:졸업).*(?:축하|마쳤|참석|수고했|했네)',
'event_13_last_campus':r'(?:우리|함께|같이|마지막).*(?:캠퍼스|학교|추억).*(?:걷|돌아보|이야기|둘러보)',
'event_14_after_graduation':r'(?:졸업|앞으로|우리).*(?:함께|관계|연애).*(?:이어가|유지하|계속하|만나)' ,
'event_15_new_life':r'(?:우리|서로|함께).*(?:새 생활|새로운 생활|직장|졸업 후).*(?:응원|이야기|지지|적응)',
'event_16_anniversary':r'(?:우리|함께|오늘).*(?:기념일|이 년|2년).*(?:축하|기억|보내|보내자)',
}
SUB_MEANINGS={
'sub_01_cafe':r'(?:우리|같이|함께).*(?:커피|라테|카페).*(?:마시|이야기|얘기|즐기)',
'sub_02_rain':r'(?:우산|비가|비 오).*(?:같이|함께|나눠|씌워).*(?:쓰|가|걸|줄|가자)',
'sub_03_dinner':r'(?:같이|함께|우리).*(?:저녁|식사|밥).*(?:먹|하|즐기)',
'sub_04_photo':r'(?:같이|함께|우리).*(?:사진).*(?:찍|남기)',
'sub_05_exam':r'(?:시험|공부).*(?:같이|함께).*(?:준비|하자|정리)',
'sub_06_festival':r'(?:우리|함께|같이).*(?:축제).*(?:즐기|돌아보|구경|보자)',
'sub_07_movie':r'(?:우리|함께|같이).*(?:영화).*(?:보자|봐|이야기|얘기)',
'sub_08_birthday':r'(?:생일|5월 17일).*(?:축하|함께|기념)',
'sub_09_past_love':r'(?:네|너|서윤|괜찮다면).*(?:과거|예전|연애).*(?:들려|이야기|얘기|들을)',
'sub_10_night_chat':r'(?:오늘|우리|각자|집에서).*(?:밤|연락|전화).*(?:이야기|얘기|나누|하자)',
'sub_11_work':r'(?:직장|일|회사).*(?:힘들|고민|얘기|이야기).*(?:들을|들어|경청|말해)',
'sub_12_gift':r'(?:네|너|서윤|이|작은).*(?:편지|선물).*(?:준비|주고|줄|받아)',
}

# Explicit non-romantic/deferral choices are legitimate event outcomes, not
# negated positive actions. Each grammar is scoped to the current event/result.
BRANCHES={
('event_06_personal_meeting','declined'):r'(?:이번|오늘|지금).*(?:개인적|사적인|둘만의|따로).*(?:만남|약속).*(?:가지 않을래|원하지 않아|하지 않을래|다음으로 미룰래|거절할게).*',
('event_06_personal_meeting','skipped'):r'(?:이번|지금).*(?:만남|데이트).*(?:건너뛰|다음으로 미루|넘어가).*',
('event_07_feelings','ordinary'):r'(?:우리|지금은|오늘은|친구로).*(?:친구|평범|일상).*(?:대화|이야기|얘기).*(?:하자|나누자|해요).*',
('event_07_feelings','not_disclosed'):r'(?:지금|아직|오늘).*(?:마음|감정).*(?:말하지 않을|이야기(?:를)?\s*하지 않을|꺼내지 않을|다음에|나중에).*',
('event_08_confession','skipped'):r'(?:지금|당장은|우리).*(?:고백|연애|사귀).*(?:하지 않|생각 없|원하지 않).*(?:친구|지내|남고).*',
('event_08_confession','deferred'):r'(?:지금|아직|당장은).*(?:고백|교제).*(?:보류|미루|나중).*',
('event_11_relationship_crisis','friend_support'):r'(?:친구로서|친구인).*(?:네|너|서윤).*(?:미래|진로|선택).*(?:응원|존중|지지).*',
}
def branch_evidence(eid,outcome,text):
 if not safe_evidence(text):return False
 pattern=BRANCHES.get((eid,outcome))
 return bool(pattern and re.fullmatch(pattern,clean(text)))

def outcome_evidence(eid,outcome,text,rule):
 if branch_evidence(eid,outcome,text):return True
 if not safe_evidence(text) or re.search(r'않|안 |못 |싫|다면|라면|(?:할까|될까)[?？]?$',text):return False
 if eid=='event_14_after_graduation' and outcome=='parted':return re.fullmatch(r'(?:졸업|앞으로|우리).*(?:각자|서로).*(?:길|진로|미래).*(?:응원|선택|걸어|가자).*',clean(text)) is not None
 if outcome==rule.positive and eid in SUB_MEANINGS:return re.fullmatch(SUB_MEANINGS[eid]+r'.*',clean(text)) is not None
 # Only the canonical positive outcome may use the broader paraphrase. Branches
 # with rejection/negative decisions still require their own original evidence.
 return outcome==rule.positive and eid in MEANINGS and re.fullmatch(r'(?:(?:우리|함께|같이|제가|내가)\s*)?'+MEANINGS[eid]+r'.*',clean(text)) is not None
