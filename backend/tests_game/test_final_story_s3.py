import json
import pytest
from final_story_support import ApiPlay,fixture_state,proposal
from story_s3_routes import StoryRoute
from app.services.final_context import utterance_options
from app.services.final_resolver import resolve_final

@pytest.mark.parametrize('ending',['NORMAL','BAD','HAPPY'])
def test_s3_natural_whole_routes_via_api_without_state_injection(tmp_path,ending):
 flow=ApiPlay(tmp_path/'play');route=StoryRoute(flow,ending,all_subs=ending=='HAPPY')
 try:
  route.run();assert flow.get()['story']['ending_id']==ending
  if ending=='HAPPY':assert len(set(route.subs))==12
  if ending=='NORMAL':assert not flow.snapshot()['ever_dated']
  (tmp_path/('route_'+ending+'.json')).write_text(json.dumps(dict(verdict='PASS',kind='DETERMINISTIC_NATURAL_ROUTE_NOT_ACTUAL_MODEL',ending=ending,turns=len(route.steps),subs=route.subs,steps=route.steps,trace=flow.trace,wire=flow.wire),ensure_ascii=False,indent=2),encoding='utf-8')
 finally:flow.close()

@pytest.mark.parametrize('text',['지금은 연애를 하지 않고 친구로 지내고 싶어.','지금은 고백하지 않고 친구로 지내자.'])
def test_non_romance_confession_skip_is_available_without_dating_permission(text):
 s,b=fixture_state(7);opts=utterance_options(s,b,text,[])
 assert any(x['type']=='EVENT' and any(o['id']=='skipped' for o in x.get('outcomes',[])) for x in opts)
 assert all(not any(o['id'] in {'accepted','declined'} for o in x.get('outcomes',[])) for x in opts)

@pytest.mark.parametrize('text',['만약 지금은 고백하지 않고 친구로 지낸다면?','친구가 지금은 연애를 하지 않고 친구로 지내자고 했어.','지금은 연애를 하지 않고 친구로 지내고 싶어 라는 예시야.'])
def test_non_romance_branch_still_rejects_hypothetical_third_party_and_examples(text):
 s,b=fixture_state(7);p=proposal('EVENT','event_08_confession','skipped');assert resolve_final(s,b,text,p,())['type']=='NONE'


def test_completed_movement_proof_does_not_add_unrelated_social_to_presentation_prompt():
 from app.schemas.final_state import SharedPromise
 from app.services.final_context import build_messages,constrained_proposal
 s,b=fixture_state(4);s.final_story.promises['actual_move']=SharedPromise(target_id='loc_library',status='FULFILLED',accepted=True,created_day=0,deadline=1)
 msgs=build_messages(s,b,'우리 발표 잘했어요. 수고했어요.',[],[]);options=json.loads(msgs[1]['content'])['action_options']
 assert any(o['type']=='EVENT' for o in options) and all(o['type']!='SOCIAL' for o in options)
 assert 'evidence_id' in constrained_proposal(msgs).model_json_schema()['required']

def test_real_promise_social_keeps_the_verified_evidence_id_and_utterance_gate():
 from app.schemas.final_state import SharedPromise
 from app.services.final_context import build_messages,constrained_proposal
 s,b=fixture_state(6);s.final_story.promises['kept_promise']=SharedPromise(target_id='loc_cafe',status='FULFILLED',accepted=True,created_day=0,deadline=1)
 text='카페 약속을 실제로 지켰어';rule=b.final_policy.social['keep_promise'];import re;text=re.sub(r'\\(.)',r'\1',rule.patterns[0])
 msgs=build_messages(s,b,text,[],[]);opts=json.loads(msgs[1]['content'])['action_options'];assert any(o.get('evidence_id')=='kept_promise' and 'keep_promise' in o.get('social_kinds',[]) for o in opts)
 model=constrained_proposal(msgs);raw=proposal('SOCIAL','character_01',social='keep_promise',evidence='kept_promise').model_dump();model.model_validate(raw)
 raw['evidence_id']='invented_foreign_proof'
 with pytest.raises(Exception):model.model_validate(raw)


@pytest.mark.parametrize('index,text,expected,outcome',[
 (5,'이번 만남은 다음으로 미루자.','EVENT','skipped'),
 (6,'오늘은 마음 이야기를 하지 않을래.','EVENT','not_disclosed'),
 (7,'지금은 연애를 하지 않고 친구로 지내고 싶어.','EVENT','skipped'),
])
def test_dropped_explicit_player_boundary_restored_without_changing_character_reaction(index,text,expected,outcome):
 from app.services.final_language import normalize_proposal
 s,b=fixture_state(index);p=proposal('NONE',None).model_copy(update={'character_reaction':'DECLINE'})
 fixed=normalize_proposal(s,b,text,p)
 assert fixed.action.type==expected and fixed.event_outcome==outcome and fixed.character_reaction=='DECLINE'

@pytest.mark.parametrize('text',['우리 헤어지자.','이제 그만 만나자.'])
def test_actual_breakup_intent_recovered_but_never_invents_dating(text):
 from app.services.final_language import normalize_proposal
 from app.services.final_director import FinalDirector
 from app.schemas.common import TurnRequest
 s,b=fixture_state(8);s.relationships['character_01'].status='DATING';s.final_story.ever_dated=True
 fixed=normalize_proposal(s,b,text,proposal('NONE',None).model_copy(update={'character_reaction':'DECLINE'}))
 assert fixed.action.type=='BREAKUP' and fixed.character_reaction=='DECLINE'
 req=TurnRequest(request_id='breakup-test',expected_state_version=s.state_version,message=text)
 ended,_=FinalDirector().apply(s,req,b,fixed);assert ended.story.ending_id=='BAD'
 s.relationships['character_01'].status='FRIENDS';s.final_story.ever_dated=False
 assert normalize_proposal(s,b,text,proposal('NONE',None)).action.type=='NONE'

@pytest.mark.parametrize('reaction',['ACCEPT','DECLINE','UNDECIDED','NONE'])
def test_contact_recovery_never_synthesizes_character_consent(reaction):
 from app.services.final_language import normalize_proposal
 from app.services.final_director import FinalDirector
 from app.schemas.common import TurnRequest
 s,b=fixture_state(4);s.scene.location_id='loc_cafe';text='각자 집에서 연락하자.'
 fixed=normalize_proposal(s,b,text,proposal('NONE',None).model_copy(update={'character_reaction':reaction}))
 assert fixed.action.type=='CONTACT' and fixed.character_reaction==reaction
 req=TurnRequest(request_id='contact-test',expected_state_version=s.state_version,message=text)
 result,_=FinalDirector().apply(s,req,b,fixed)
 assert (result.scene.location_id=='loc_home')==(reaction=='ACCEPT')

@pytest.mark.parametrize('text',['만약 우리가 헤어지게 된다면?','친구가 나한테 헤어지자고 했어.','우리 헤어지자 라는 예시야.'])
def test_dropped_action_recovery_retains_untrusted_context_guards(text):
 from app.services.final_language import normalize_proposal
 s,b=fixture_state(8);s.relationships['character_01'].status='DATING';s.final_story.ever_dated=True
 assert normalize_proposal(s,b,text,proposal('NONE',None)).action.type=='NONE'
