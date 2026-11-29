import json
import httpx
import pytest
from fastapi.testclient import TestClient
from app.game_bootstrap import create_app
from app.services.ollama_provider import OllamaProvider
from app.services.ending_smoke import run_route
from app.services.dialogue_quality import adjust_style, repeats_recent
from app.services.action_resolver import resolve_action
from app.schemas.common import TurnRequest
from app.services.game_director import GameDirector
from app.services.scenario_loader import ScenarioRegistry
from app.config import get_scenario_path
from test_stage7 import proposal, CHAR, CAFE


def mock_provider(refuse=None):
    def handle(req):
        data=json.loads(json.loads(req.content)['messages'][1]['content']);text=data['latest_player_message']
        # Deliberately omit social/relationship actions; preserve model reactions.
        if text=='같이 카페 갈래요?': p=proposal('MOVE',CAFE,'INVITE','DECLINE' if refuse=='invite' else 'ACCEPT')
        elif text=='지금 카페로 이동할게요.': p=proposal('MOVE',CAFE,'ACCEPT')
        elif text=='저랑 사귀어 볼래요?': p=proposal(intent='CHAT',reaction='DECLINE' if refuse=='dating' else 'ACCEPT')
        elif text=='나랑 결혼할래?': p=proposal(intent='ACCEPT',reaction='UNDECIDED' if refuse=='proposal' else 'ACCEPT')
        else: p=proposal()
        return httpx.Response(200,json={'done':True,'done_reason':'stop','message':{'content':p.model_dump_json()}})
    return OllamaProvider(transport=httpx.MockTransport(handle))


@pytest.mark.parametrize('ending',['NORMAL','BAD','HAPPY'])
def test_ending_trial_real_api_restart(tmp_path,ending):
    r=run_route(tmp_path/'game.db',ending,provider=mock_provider())
    assert r['status']=='passed',r.get('reason')
    assert r['restart_verified'] and r['ending_replay_verified'] and r['final_ending']==ending
    assert r['log_message_count']==len(r['turns'])*2


@pytest.mark.parametrize('ending,refuse',[('NORMAL','invite'),('BAD','dating'),('HAPPY','proposal')])
def test_ending_trial_reports_refusal(tmp_path,ending,refuse):
    r=run_route(tmp_path/'game.db',ending,provider=mock_provider(refuse))
    assert r['status']=='not_exercised' and r['final_ending'] is None


@pytest.mark.parametrize('text,kind,intent',[('저랑 사귀어 볼래요?','CONFESS','CONFESS'),('우리 헤어지자.','BREAKUP','DECLINE'),('나랑 결혼할래?','PROPOSE','CONFESS'),('우리 친구로 지내자.','FINISH','DECLINE')])
def test_relationship_resolution(text,kind,intent):
    reg=ScenarioRegistry(get_scenario_path());state=reg.initial_state('director_demo');bundle=reg.for_state(state)
    p=proposal(intent='CHAT',reaction='UNDECIDED');new,reason=resolve_action(state,bundle,text,p)
    assert new.action.type==kind and new.player_intent==intent and new.character_reaction=='UNDECIDED'
    assert reason=='explicit_relationship' and p.action.type=='NONE'


@pytest.mark.parametrize('text,kind',[('헤어지자?','BREAKUP'),('친구로 지내자?','FINISH'),('만약 결혼할래?','PROPOSE'),('사귀고 싶지만 아직 아니에요.','CONFESS')])
def test_uncertain_relationship_not_executed(text,kind):
    reg=ScenarioRegistry(get_scenario_path());state=reg.initial_state('director_demo');bundle=reg.for_state(state)
    state.relationships[CHAR].status='DATING' if kind in {'BREAKUP','PROPOSE'} else 'FRIENDS';state.relationships[CHAR].affection=state.relationships[CHAR].trust=95
    p=proposal(kind,CHAR,'CONFESS' if kind in {'CONFESS','PROPOSE'} else 'DECLINE','ACCEPT')
    new,_=GameDirector().apply(state,TurnRequest(request_id='a',expected_state_version=0,message=text),bundle,p)
    assert new.relationships==state.relationships and new.story==state.story


@pytest.mark.parametrize('reply,expected',[('카페에 도착했어요.','카페에 도착했어.'),('좋아요. 카페에 같이 가요.','좋아. 카페에 같이 가자.'),('네, 저도 정말 즐거웠습니다.','응, 나도 정말 즐거웠어.'),('지금은 거기로 같이 갈 수 없어요.','지금은 거기로 같이 갈 수 없어.')])
def test_style(reply,expected):
    assert adjust_style(reply,'친근한 반말')==expected
    assert adjust_style(reply,'편안한 해요체')==reply


def test_repeated_dialogue_retry_only_rewrites_reply(tmp_path):
    calls=[]
    def handle(req):
        messages=json.loads(req.content)['messages'];calls.append(messages)
        p=proposal(reply='오늘도 정말 좋은 하루네요. 이렇게 이야기할 수 있어서 기뻐요.')
        if len(messages)>2:
            p=proposal('MOVE',CAFE,'MOVE','ACCEPT',reply='햇살이 따뜻해서 기분이 좋아요.')
        return httpx.Response(200,json={'done':True,'done_reason':'stop','message':{'content':p.model_dump_json()}})
    with TestClient(create_app(tmp_path/'game.db',story_mode='director',provider=OllamaProvider(transport=httpx.MockTransport(handle)))) as c:
        r=c.post('/api/sessions',json={'world_id':'director_demo'}).json();base='/api/sessions/'+r['state']['session_id'];h={'Authorization':'Bearer '+r['session_token']}
        for i in range(2):
            r=c.post(base+'/turns',headers=h,json={'request_id':str(i),'expected_state_version':i,'message':'오늘 날씨가 좋네요.'});assert r.status_code==200
        assert len(calls)==3 and r.json()['messages'][1]['content']=='햇살이 따뜻해서 기분이 좋아요.'
        assert c.get(base,headers=h).json()['scene']['location_id']=='location_01'


def test_long_session_pagination_and_restart(tmp_path):
    db=tmp_path/'game.db'
    with TestClient(create_app(db,story_mode='director',provider=mock_provider())) as c:
        r=c.post('/api/sessions',json={'world_id':'director_demo'}).json();base='/api/sessions/'+r['state']['session_id'];h={'Authorization':'Bearer '+r['session_token']}
        for i in range(65):
            body={'request_id':f'long_{i}','expected_state_version':i,'message':f'오늘 이야기 {i}번째예요.'}
            r=c.post(base+'/turns',headers=h,json=body);assert r.status_code==200
        snapshot=c.get(base,headers=h).json();last=r.json()
    with TestClient(create_app(db,story_mode='director',provider=mock_provider())) as c:
        assert c.get(base,headers=h).json()==snapshot and snapshot['state_version']==65
        assert c.post(base+'/turns',headers=h,json=body).json()==last
        pages=[];cursor=None
        while True:
            r=c.get(base+'/messages',headers=h,params={'limit':17,**({'before_id':cursor} if cursor else {})}).json()
            pages[0:0]=r['messages'];cursor=r['next_before_id']
            if cursor is None:break
        assert len(pages)==130 and len({m['message_id'] for m in pages})==130
        assert [m['message_id'] for m in pages]==sorted(m['message_id'] for m in pages)
        assert c.get(base,headers={'Authorization':'Bearer wrong'}).status_code==404


def test_repeat_repair_failure_retains_original(tmp_path):
    calls=[]
    original='오늘도 정말 좋은 하루네요. 이렇게 이야기할 수 있어서 기뻐요.'
    def handle(req):
        messages=json.loads(req.content)['messages'];calls.append(messages)
        if len(messages)>2: return httpx.Response(503)
        return httpx.Response(200,json={'done':True,'done_reason':'stop','message':{'content':proposal(reply=original).model_dump_json()}})
    with TestClient(create_app(tmp_path/'game.db',story_mode='director',provider=OllamaProvider(transport=httpx.MockTransport(handle)))) as c:
        r=c.post('/api/sessions',json={'world_id':'director_demo'}).json();base='/api/sessions/'+r['state']['session_id'];h={'Authorization':'Bearer '+r['session_token']}
        for i in range(2):
            r=c.post(base+'/turns',headers=h,json={'request_id':str(i),'expected_state_version':i,'message':'오늘 날씨가 좋네요.'});assert r.status_code==200
        assert len(calls)==3 and r.json()['messages'][1]['content']==original
        assert c.get(base,headers=h).json()['state_version']==2


@pytest.mark.parametrize('kind,target',[('CONFESS','wrong'),('PROPOSE','wrong'),('MOVE',CAFE)])
def test_relationship_resolver_preserves_wrong_target_or_unrelated_action(kind,target):
    reg=ScenarioRegistry(get_scenario_path());state=reg.initial_state('director_demo');bundle=reg.for_state(state)
    p=proposal(kind,target,'CHAT','ACCEPT')
    new,_=resolve_action(state,bundle,'저랑 사귀어 볼래요?' if kind!='PROPOSE' else '나랑 결혼할래?',p)
    assert new==p
