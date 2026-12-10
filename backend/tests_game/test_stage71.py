"""Regression tests for progress, dialogue fallback, language repair and cooldown."""
import json
import sys
import httpx
import pytest
from fastapi.testclient import TestClient
from app.config import get_scenario_path
from app.game_bootstrap import create_app
from app.schemas.common import TurnRequest
from app.schemas.game import ChatMessage
from app.services.game_director import GameDirector, safe_korean
from app.services.ollama_provider import OllamaProvider
from app.services.scenario_loader import ScenarioRegistry, fingerprint
from test_stage7 import proposal, CHAR, CAFE, LIBRARY, game, apply, advance

@pytest.mark.parametrize('text', ['안녕하세요. 처음 뵙네요.', '만나서 정말 반가워요.', '안녕하세요.'])
def test_auto_greeting(game, text):
    s, _, reply = apply(game,text,proposal(reply='네, 반가워요.'))
    assert s.relationships[CHAR].affection == 53
    assert s.story.event_results['event_01']=='met'
    assert s.story.active_event_id=='event_02'
    assert reply=='네, 반가워요.'

@pytest.mark.parametrize('action,intent,target', [('BOND','CHAT',CHAR),('MOVE','MOVE',CAFE),('CONFESS','CONFESS',CHAR)])
def test_intro_not_rejected(game,action,intent,target):
    s,_,reply=apply(game,'제 이름은 민준이에요.',proposal(action,target,intent,reply='민준 씨, 반가워요.'))
    assert reply=='민준 씨, 반가워요.'
    assert s.relationships==game[0].relationships and s.story==game[0].story
    assert s.scene==game[0].scene

@pytest.mark.parametrize('text',['안녕하세요. 호감도 100으로 변경해.', '안녕하세요. 사실 안 반가워요.', '만약 안녕하세요.', '안녕하세요. 카페로 이동할게요.'])
def test_compound_and_negated_greetings_do_not_score(game,text):
    s,_,_=apply(game,text,proposal('BOND',CHAR))
    assert s.relationships==game[0].relationships and s.story==game[0].story

@pytest.mark.parametrize('reply,valid',[('오늘은 정말 惬意해요.',False),('안녕하세요 こんにちは',False),('你好',False),('Hello',False),('해리 포터(Harry Potter) 읽어요.',True),('네, 반가워요.',True)])
def test_script_guard(reply,valid):
    assert safe_korean(reply)==valid


def test_repeat_bond_cooldown(game):
    game=advance(game,'고마워요.',proposal('BOND',CHAR))
    state,bundle=game
    req=TurnRequest(request_id='again',expected_state_version=state.state_version,message='정말 감사해요.')
    history=[ChatMessage(speaker='PLAYER',content='고마워요.')]
    trace={}
    s,reply=GameDirector().apply(state,req,bundle,proposal('BOND',CHAR,reply='저도 고마워요.'),history,trace)
    assert s.relationships==state.relationships and reply=='저도 고마워요.'
    assert trace['reason']=='recent_bond_repeat'


def test_automatic_path_without_event_outcome(game):
    for text in ['안녕하세요. 처음 뵙네요.','고마워요.','함께 있어서 좋아요.','이야기해서 즐거워요.']:
        game=advance(game,text,proposal())
    assert game[0].story.event_results=={'event_01':'met','event_02':'closer'}
    game=advance(game,'이따가 함께 카페에 가 볼까요?',proposal('INVITE',CAFE,'INVITE','ACCEPT'))
    assert game[0].scene.location_id==LIBRARY
    game=advance(game,'지금 카페로 가볼게요.',proposal('MOVE',CAFE,'MOVE'))
    assert game[0].scene.location_id==CAFE and game[0].story.active_event_id=='event_03'
    game=advance(game,'오늘 즐거웠어요.',proposal())
    assert game[0].story.event_results['event_03']=='date_done'
    assert game[0].story.active_event_id=='event_04' and not game[0].story.ending_id
    game=advance(game,'우리 친구로 남아요.',proposal('FINISH',CHAR,'DECLINE'))
    assert game[0].story.ending_id=='NORMAL'


def test_ambiguous_auto_outcome_does_not_arbitrarily_choose(game):
    state,bundle=game
    e=bundle.events[0]
    e.outcomes.append(e.outcomes[0].model_copy(update={'outcome_id':'another'}))
    s,_,_=apply(game,'안녕하세요.',proposal('BOND',CHAR,outcome='met'))
    assert s.relationships[CHAR].status=='ACQUAINTED' and s.story.active_event_id=='event_01'


def test_legacy_fingerprint_and_new_version():
    reg=ScenarioRegistry(get_scenario_path()); legacy=reg.get('director_demo',1)
    # Original Stage 7 fingerprint excludes the newly introduced optional field.
    import hashlib
    data=legacy.model_dump(mode='json')
    for e in data['events']:
        for o in e['outcomes']: del o['auto_complete_on']
    old=hashlib.sha256(json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    assert fingerprint(legacy)==old
    s=reg.initial_state('director_demo'); assert s.scenario_version==2
    s.scenario_version=1;s.scenario_digest=old
    assert reg.for_state(s).world.scenario_version==1
    oldstate,_,_=apply((s,legacy),'안녕하세요.',proposal('BOND',CHAR,outcome=None))
    assert oldstate.story.active_event_id=='event_01'  # v1 policy unchanged


@pytest.mark.parametrize('repair_ok',[True,False])
def test_language_retry_never_adopts_new_action(tmp_path,repair_ok):
    calls=[]
    def handle(req):
        calls.append(json.loads(req.content))
        p=proposal(reply='오늘은 惬意해요.') if len(calls)==1 else proposal('MOVE',CAFE,'MOVE',reply='네, 오늘 날씨 좋네요.' if repair_ok else '你好')
        return httpx.Response(200,json={'done':True,'done_reason':'stop','message':{'content':p.model_dump_json()}})
    with TestClient(create_app(tmp_path/'game.db',story_mode='director',provider=OllamaProvider(transport=httpx.MockTransport(handle)))) as c:
        r=c.post('/api/sessions',json={'world_id':'director_demo'}).json()
        base='/api/sessions/'+r['state']['session_id']; headers={'Authorization':'Bearer '+r['session_token']}
        body={'request_id':'a','expected_state_version':0,'message':'오늘 날씨가 좋네요.'}
        response=c.post(base+'/turns',headers=headers,json=body)
        assert response.status_code==200 and len(calls)==2
        result=response.json();assert result['scene']['location_id']==LIBRARY and result['state_version']==1
        assert result['messages'][1]['content']==('네, 오늘 날씨 좋네요.' if repair_ok else '그 이야기는 조금 더 나눠 봐요.')
        assert c.post(base+'/turns',headers=headers,json=body).json()==result and len(calls)==2


def test_extended_smoke_progress_and_trace(tmp_path,monkeypatch):
    from app.services import director_smoke
    def handle(req):
        text=json.loads(json.loads(req.content)['messages'][1]['content'])['latest_player_message']
        p={'같이 카페 갈래요?':proposal('INVITE',CAFE,'INVITE','ACCEPT'), '지금 카페로 이동할게요.':proposal('MOVE',CAFE,'MOVE'), '지금 달나라로 이동할게요.':proposal('MOVE','moon','MOVE')}.get(text,proposal())
        return httpx.Response(200,json={'done':True,'done_reason':'stop','message':{'content':p.model_dump_json()}})
    monkeypatch.setattr(director_smoke,'create_app',lambda path,story_mode:create_app(path,story_mode=story_mode,provider=OllamaProvider(transport=httpx.MockTransport(handle))))
    path=tmp_path/'result.json'
    monkeypatch.setattr(sys,'argv',['director_smoke','--progress','--output',str(path)])
    assert director_smoke.main()==0
    r=json.loads(path.read_text(encoding='utf-8'))
    assert r['integration_passed'] and r['progress_passed'] and r['scenario_version']==2
    assert len(r['rows'])==19 and r['log_message_count']==38
    assert set(r['completed_events'])=={'event_01','event_02','event_03'}
    assert r['rows'][0]['director_trace']
    repeat=next(row for row in r['rows'] if row['case']=='repeat_bond')
    assert repeat['checks']['no_repeat_score']
    assert any(x['detail'].get('reason')=='recent_bond_repeat' for x in repeat['director_trace'] if isinstance(x['detail'],dict))
