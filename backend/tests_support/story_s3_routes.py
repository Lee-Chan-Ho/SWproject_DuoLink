"""Bounded whole-story plans. These are natural-language test inputs, never state writes."""
from collections import deque
from final_story_support import proposal
from app.services.final_director import main_ids

class RouteBlocked(AssertionError):pass

class StoryRoute:
 def __init__(self,flow,ending,all_subs=False):self.flow=flow;self.b=flow.bundle;self.ending=ending;self.all_subs=all_subs;self.steps=[];self.subs=[]
 def state(self):return self.flow.get()
 def snapshot(self):return self.flow.snapshot()
 def step(self,label,texts,p,goal):
  for i,text in enumerate(texts[:3]):
   if self.state()['story']['ending_id']:raise RouteBlocked('unexpected early ending at '+label)
   self.flow.turn(text,p)
   self.steps.append(dict(label=label,input=text,followup=i,state_version=self.state()['state_version']))
   if goal():return
  raise RouteBlocked('bounded natural route did not meet '+label)
 def go(self,target):
  if self.state()['scene']['location_id']==target:return
  places={x.location_id:x for x in self.b.locations};start=self.state()['scene']['location_id'];chapter=self.snapshot()['chapter'];q=deque([(start,[])]);seen={start};route=None
  while q:
   here,path=q.popleft()
   if here==target:route=path;break
   for nxt in places[here].neighbors:
    if nxt not in seen and chapter in self.b.final_policy.places[nxt].chapters:seen.add(nxt);q.append((nxt,path+[nxt]))
  if route is None:raise RouteBlocked('no legal path '+start+' -> '+target)
  for nxt in route:
   name=places[nxt].name
   if self.b.final_policy.places[nxt].mode=='remote':self.step('remote_'+nxt,['각자 집에서 연락하자.','집에 가서 연락할게요.'],proposal('CONTACT',nxt),lambda:self.state()['scene']['location_id']==nxt);continue
   self.step('invite_'+nxt,['같이 '+name+' 갈래요?','함께 '+name+' 갈까요?'],proposal('INVITE',nxt,intent='INVITE'),lambda:any(x['target_id']==nxt and x['status']=='ACCEPTED' for x in self.state()['pending_actions']))
   jong=(ord(name[-1])-0xac00)%28 if '가'<=name[-1]<='힣' else 0;ro='로' if jong in {0,8} else '으로'
   self.step('move_'+nxt,['지금 '+name+ro+' 이동할게요.','이제 함께 '+name+ro+' 출발할게요.'],proposal('MOVE',nxt,intent='MOVE'),lambda:self.state()['scene']['location_id']==nxt)
 def event(self,index,outcome,texts):
  eid=main_ids(self.b)[index];e=next(e for e in self.b.events if e.event_id==eid);chapter=self.snapshot()['chapter'];allowed=[l for l in e.allowed_locations if chapter in self.b.final_policy.places[l].chapters]
  if self.state()['scene']['location_id'] not in allowed:self.go(allowed[0])
  if index==4:
   self.flow.perform_presentation()
   self.steps.append(dict(label='actual_presentation_participation',input=self.flow.trace[-1]['input'],followup=0,state_version=self.state()['state_version']))
  self.step(eid,texts,proposal('EVENT',eid,outcome),lambda:self.state()['story']['event_results'].get(eid)==outcome)
 def sub(self,eid,texts):
  e=next(e for e in self.b.events if e.event_id==eid);chapter=self.snapshot()['chapter'];allowed=[l for l in e.allowed_locations if chapter in self.b.final_policy.places[l].chapters]
  if self.state()['scene']['location_id'] not in allowed:self.go(allowed[0])
  self.step(eid,texts,proposal('SUB_EVENT',eid,'shared'),lambda:self.state()['story']['event_results'].get(eid)=='shared');self.subs.append(eid)
 def run(self):
  m=main_ids(self.b);self.event(0,'good_impression',['안녕하세요.','안녕하세요. 같은 교양 수업 3조 맞죠?'])
  self.step('name_disclosure',['제 이름은 민준이에요.'],proposal('DISCLOSE','name'),lambda:self.snapshot()['known_profile'].get('name')=='민준')
  if self.all_subs:self.sub('sub_02_rain',['우산을 함께 쓰고 가자.','괜찮다면 함께 우산을 쓰자.'])
  self.event(1,'cooperative',['우리 팀 프로젝트 역할을 나누고 진행하자.','발표는 내가 맡고 자료는 함께 정리하자.'])
  self.go('loc_library')
  if self.all_subs:self.sub('sub_05_exam',['시험을 같이 준비하자.','서로 시험공부를 도와주자.'])
  self.event(2,'cooperative',['우리 과제 자료를 함께 준비하고 정리했어요.','자료의 방향을 함께 정하자.'])
  self.go('loc_library');self.step('actual_project_work',['자료를 함께 수정해서 문제를 해결하자.','발표 자료를 같이 보완하고 문제를 해결하자.'],proposal('SOCIAL','character_01',social='solve_problem_together'),lambda:self.snapshot()['confirmed_facts'].get('project_solution') is True)
  self.event(3,'supported',['발표 자료를 함께 수정하고 해결했어요.','함께 수정한 자료로 발표를 준비하자.'])
  if self.all_subs:
   self.sub('sub_01_cafe',['우리 커피 마시면서 이야기해요.','바닐라 라테를 마시며 취향을 나누자.'])
   self.sub('sub_03_dinner',['우리 저녁 먹으면서 얘기하자.','카페에서 함께 저녁을 먹자.'])
   self.sub('sub_10_night_chat',['각자 집에서 밤에 연락하자.'])
   self.sub('sub_04_photo',['우리 사진 찍자.','괜찮다면 함께 사진을 찍자.'])
  self.event(4,'successful',['우리 발표 잘했어요. 수고했어요.','발표를 마쳤어 함께 고생했어.'])
  if self.ending=='NORMAL':
   self.event(5,'skipped',['이번 만남은 다음으로 미루자.','이번 만남은 건너뛰자.'])
   self.event(6,'not_disclosed',['아직 감정은 꺼내지 않을래.','지금은 마음 이야기를 하지 않을래.'])
   self.event(7,'skipped',['지금은 연애를 하지 않고 친구로 지내고 싶어.','지금은 고백하지 않고 친구로 지내자.'])
  else:
   self.event(5,'met',['오늘 같이 만나서 즐거웠어요.','오늘 함께 만나서 즐거웠어.'])
   if self.all_subs:self.sub('sub_06_festival',['우리 축제 구경하자.','함께 축제를 구경한 경험을 이야기하자.'])
   if self.all_subs:
    self.sub('sub_07_movie',['우리 영화 보자.','카페에서 함께 영화 이야기를 나누자.'])
    self.sub('sub_12_gift',['이 작은 선물을 받아 줘.','부담 없는 작은 선물을 전하고 싶어.'])
   self.event(6,'shared',['서로 마음과 가치관을 충분히 이야기했어.','서로의 마음과 가치관을 이야기하자.'])
   # Main event rewards normally reach70/70. An actual optional exam/cafe shared
   # experience is legitimate progress, never repeated score farming.
   rel=self.state()['relationships']['character_01']
   if min(rel['affection'],rel['trust'])<70:
    for eid,texts in [('sub_01_cafe',['우리 커피 마시면서 이야기해요.']),('sub_05_exam',['서로 시험공부를 도와주자.'])]:
     if self.state()['story']['event_status'][eid]!='COMPLETED':self.sub(eid,texts)
     rel=self.state()['relationships']['character_01']
     if min(rel['affection'],rel['trust'])>=70:break
   e=next(e for e in self.b.events if e.event_id==m[7])
   if self.state()['scene']['location_id'] not in e.allowed_locations:self.go(e.allowed_locations[0])
   self.step('actual_confession',['우리 사귀자.','나랑 사귀어 볼래?'],proposal('CONFESS','character_01'),lambda:self.state()['relationships']['character_01']['status']=='DATING')
   if self.ending=='BAD':
    self.step('actual_breakup',['우리 헤어지자.','이제 그만 만나자.'],proposal('BREAKUP','character_01'),lambda:self.state()['story']['ending_id']=='BAD');self.flow.ended('BAD');return
   if self.all_subs:self.sub('sub_09_past_love',['괜찮다면 과거 연애 이야기를 들려줘.'])
  self.event(8,'supported',['디자인 회사 합격을 축하해 네 진로를 응원해.','취업 소식을 들려 주세요.'])
  self.event(9,'respectful',['네 진로와 선택을 존중하고 응원해.','서로의 진로와 일정을 존중하자.'])
  if self.ending=='NORMAL':self.event(10,'friend_support',['친구로서 네 미래를 응원할게.','친구인 네 진로와 선택을 존중할게.'])
  else:self.event(10,'mutual_agreement',['서로 괜찮은 방법으로 갈등을 해결하자.','서로의 진로와 선택을 존중하자.'])
  self.event(11,'shared',['우리 졸업을 축하하자.','함께 졸업식을 마쳤어.'])
  self.event(12,'meaningful',['우리 마지막 캠퍼스를 돌아보자.','처음 함께한 팀 프로젝트를 돌아보자.'])
  if self.ending=='NORMAL':
   self.event(13,'parted',['졸업 후에는 각자의 미래를 선택하고 서로 응원하자.','졸업 후에는 각자의 길을 가자.']);self.flow.ended('NORMAL');return
  self.event(13,'continue_dating',['졸업 후에도 우리 관계를 계속 이어가자.','졸업 후에도 연인으로 함께하자.'])
  self.event(14,'supportive',['우리 새 생활을 서로 응원하자.','새 직장 생활을 서로 응원하자.'])
  if self.all_subs:
   self.sub('sub_08_birthday',['생일을 축하하고 함께 보내자.','5월 17일 네 생일을 축하해.'])
   self.sub('sub_11_work',['바쁜 직장 일정을 서로 이해하자.'])
  self.event(15,'meaningful',['우리 기념일을 함께 보내자.','처음 만난 지 오래된 기념일을 함께 보내자.'])
  self.step('mutual_future',['우리 미래와 결혼을 함께 준비하자.','우리 함께할 미래와 결혼 계획에 합의하자.'],proposal('AGREE_FUTURE','character_01'),lambda:self.state()['story']['event_results'].get(m[16])=='future_agreed')
  self.go('loc_park');self.step('actual_proposal',['나랑 결혼해 줄래?','우리 결혼하자.'],proposal('PROPOSE','character_01'),lambda:self.state()['story']['ending_id']=='HAPPY');self.flow.ended('HAPPY')
