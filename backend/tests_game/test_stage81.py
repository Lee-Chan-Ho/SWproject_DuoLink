"""Regression for actual Stage 8 proposals; no real model or saved-game edits."""
import json
from pathlib import Path
import httpx
import pytest
from app.schemas.director import DirectorProposal
from app.services.ending_smoke import run_route
from app.services.ollama_provider import OllamaProvider
from test_stage7 import game, proposal, CHAR, CAFE, CAMPUS, LIBRARY, advance
from test_stage72 import decision

LIVE = json.loads((Path(__file__).parent/'fixtures/stage81_live_failures.json').read_text(encoding='utf-8'))

def live(name):
    return DirectorProposal.model_validate(LIVE[name]['proposal'])

@pytest.mark.parametrize('name',['invite_v8','bad_invite_v8','happy_invite_v8','invite_v72'])
def test_logged_invitation_and_departure(game,name):
    s,_,trace=decision(game,LIVE[name]['player'],live(name))
    assert trace['approved'] and s.scene.location_id==LIBRARY
    assert s.pending_actions[0].status=='ACCEPTED' and s.pending_actions[0].target_id==CAFE
    s,_,trace=decision((s,game[1]),'지금 카페로 이동할게요.',proposal('MOVE',None,'MOVE'))
    assert trace['approved'] and s.scene.location_id==CAFE and not s.pending_actions

@pytest.mark.parametrize('reaction',['DECLINE','UNDECIDED','NONE'])
def test_missing_invite_target_does_not_invent_consent(game,reaction):
    s,_,trace=decision(game,'같이 카페 갈래요?',proposal('INVITE',None,'INVITE',reaction))
    assert not trace['approved'] and not s.pending_actions and trace['reason']=='character_not_accepting'
    assert trace['character_reaction']==reaction

@pytest.mark.parametrize('text,target',[('같이 카페 갈래요?',CAMPUS),('같이 달나라 갈래요?',None),('같이 카페 가지 않을래요.',None),('만약 같이 카페 갈래요?',None),('"같이 카페 갈래요?"',None),('지금 카페로 이동할게요?',None),('지금 카페로 이동할게요.',None)])
def test_missing_target_no_unsafe_recovery(game,text,target):
    s,_,trace=decision(game,text,proposal('INVITE',target,'INVITE','ACCEPT'))
    assert not trace['approved'] and not s.pending_actions and s.scene.location_id==LIBRARY

@pytest.mark.parametrize('ending',['NORMAL','BAD','HAPPY'])
def test_logged_failure_routes_api(tmp_path,ending):
    def handle(req):
        text=json.loads(json.loads(req.content)['messages'][1]['content'])['latest_player_message']
        if text=='같이 카페 갈래요?': p=live('invite_v8')
        elif text=='지금 카페로 이동할게요.': p=proposal('MOVE',None,'MOVE')
        elif text=='우리 친구로 지내자.': p=live('normal_v8')
        elif text=='저랑 사귀어 볼래요?': p=proposal('CONFESS',None,'CHAT','ACCEPT')
        elif text=='우리 헤어지자.': p=proposal('BREAKUP',None,'CHAT')
        elif text=='나랑 결혼할래?': p=proposal('PROPOSE',None,'ACCEPT','ACCEPT')
        else: p=proposal()
        return httpx.Response(200,json={'done':True,'done_reason':'stop','message':{'content':p.model_dump_json()}})
    result=run_route(tmp_path/'test.db',ending,provider=OllamaProvider(transport=httpx.MockTransport(handle)))
    assert result['status']=='passed',result.get('reason')
    assert result['final_ending']==ending and result['restart_verified'] and result['memory_restart_verified'] and result['ending_replay_verified']

@pytest.mark.parametrize('text,target',[('우리 친구로 지내자.',CHAR),('우리 친구로 지내자?',CHAR),('우리 친구로 지내자.','wrong')])
def test_early_bond_not_finish(game,text,target):
    s,_,trace=decision(game,text,proposal('BOND',target,'ACCEPT'))
    assert s.story==game[0].story and trace['action']=='BOND' and not trace['approved']

from app.services.action_resolver import resolve_action
from app.services.dialogue_quality import adjust_style, repeats_recent, speaker_issue, style_issue
from app.services.director_turn import build_director_messages, build_repair_messages
from app.services.smoke_diagnostics import blocked_action
from app.schemas.game import ChatMessage
from app.game_bootstrap import create_app
from fastapi.testclient import TestClient
from test_stage8 import mock_provider
import sys

@pytest.mark.parametrize('case',['duplicate','unreachable','character_not_allowed'])
def test_missing_location_id_requires_unique_reachable_target(game,case):
    s,b=game; b=b.model_copy(deep=True)
    if case=='duplicate': b.locations[2].name=b.locations[1].name
    elif case=='unreachable': b.locations[0].neighbors.remove(CAFE)
    else: b.locations[1].allowed_characters=[]
    n,_,trace=decision((s,b),'같이 카페 갈래요?',live('invite_v8'))
    assert not trace['approved'] and not n.pending_actions and n.scene.location_id==LIBRARY

@pytest.mark.parametrize('reaction',['DECLINE','UNDECIDED'])
def test_missing_move_target_preserves_refusal(game,reaction):
    s,b=advance(game,'같이 카페 갈래요?',live('invite_v8'))
    n,_,trace=decision((s,b),'지금 카페로 이동할게요.',proposal('MOVE',None,'MOVE',reaction))
    assert not trace['approved'] and n.pending_actions==s.pending_actions and n.scene.location_id==LIBRARY

@pytest.mark.parametrize('kind,text,status,score,threshold',[('CONFESS','저랑 사귀어 볼래요?','FRIENDS',70,70),('PROPOSE','나랑 결혼할래?','DATING',85,85)])
@pytest.mark.parametrize('reaction',['NONE','DECLINE','UNDECIDED'])
def test_relationship_null_does_not_force_acceptance(game,kind,text,status,score,threshold,reaction):
    s,b=game; r=s.relationships[CHAR]; r.status=status; r.affection=r.trust=score
    n,_,trace=decision(game,text,proposal(kind,None,'CHAT',reaction))
    assert not trace['approved'] and n.relationships==s.relationships and trace['character_reaction']==reaction

@pytest.mark.parametrize('kind,text,status,score',[('CONFESS','저랑 사귀어 볼래요?','FRIENDS',69),('PROPOSE','나랑 결혼할래?','DATING',84)])
def test_relationship_missing_target_still_requires_scores(game,kind,text,status,score):
    s,b=game; r=s.relationships[CHAR]; r.status=status; r.affection=100; r.trust=score
    n,_,trace=decision(game,text,proposal(kind,None,'ACCEPT','ACCEPT'))
    assert not trace['approved'] and n.relationships==s.relationships


def relationship_event(game):
    # Reach event_04 using legal turns, not database/score modifications.
    for t in ['안녕하세요.','고마워요.','함께 있어서 좋아요.','이야기해서 즐거워요.']:
        game=advance(game,t,proposal())
    game=advance(game,'같이 카페 갈래요?',live('invite_v8'))
    game=advance(game,'지금 카페로 이동할게요.',proposal('MOVE',None,'MOVE'))
    game=advance(game,'오늘 즐거웠어요.',proposal())
    assert game[0].story.active_event_id=='event_04'
    return game

@pytest.mark.parametrize('text,target,status',[('우리 친구로 지내자?',CHAR,'FRIENDS'),('만약 친구로 지낸다면',CHAR,'FRIENDS'),('"우리 친구로 지내자."',CHAR,'FRIENDS'),('우리 친구로 지내자.', 'wrong','FRIENDS'),('우리 친구로 지내자.',CHAR,'DATING')])
def test_finish_recovery_only_unambiguous_and_pre_dating(game,text,target,status):
    s,b=relationship_event(game); s.relationships[CHAR].status=status
    n,_,trace=decision((s,b),text,proposal('BOND',target,'ACCEPT'))
    assert n.story.ending_id is None and trace['action']=='BOND'


def test_legacy_distant_finish_preserved(game):
    s,b=advance(game,'안녕하세요.',proposal())
    assert s.story.active_event_id=='event_02'
    n,_,trace=decision((s,b),'우리 친구로 지내자.',proposal('FINISH',CHAR,'DECLINE'))
    assert trace['approved'] and n.story.event_results['event_02']=='distant' and n.story.ending_id is None


def test_actual_dialogue_examples():
    assert speaker_issue('아, 안녕하세요. 저는 한서윤이라니, 처음 뵙겠습니다.','한서윤')=='malformed_self_intro'
    assert speaker_issue('서윤이랑 이렇게 대화할 수 있어 다행이에요.','한서윤')=='self_as_partner'
    assert speaker_issue('저는 한서윤이에요.','한서윤') is None
    assert speaker_issue('서윤이랑 이야기해서 좋아.','한서윤','서윤') is None
    reply='서윤이랑 이렇게 대화할 수 있어 다행이에요.'
    assert repeats_recent(reply,[ChatMessage(speaker='CHARACTER',character_id=CHAR,content=reply)])
    assert not repeats_recent('고마워요.',[ChatMessage(speaker='CHARACTER',character_id=CHAR,content='고마워요.')])
    mixed='민준님, 나도 오늘 하루가 즐거웠어. 내일 시험도 잘 보시길 바랄게.'
    assert adjust_style(mixed,'친근한 반말','민준')=='민준, 나도 오늘 하루가 즐거웠어. 내일 시험도 잘 보길 바랄게.'
    quote="아니요, 지금 '인생의 해답'이라는 책 읽고 있는데 재미있어요. 민준이도 한번 읽어볼래요?"
    fixed=adjust_style(quote,'친근한 반말','민준')
    assert fixed=="아니, 지금 '인생의 해답'이라는 책 읽고 있는데 재미있어. 민준이도 한번 읽어볼래?"
    assert style_issue(fixed,'친근한 반말') is None
    assert adjust_style("'좋아요.'라는 책이야.",'친근한 반말')=="'좋아요.'라는 책이야."

@pytest.mark.parametrize('retry_reply',['서윤이랑 이렇게 대화할 수 있어 다행이에요.','你好','우리 사귀자.','아, 오늘 날씨가 좋네요.'])
def test_quality_retry_never_changes_state(tmp_path,retry_reply):
    calls=[]
    def handle(req):
        messages=json.loads(req.content)['messages'];calls.append(messages)
        p=proposal(reply='서윤이랑 이렇게 대화할 수 있어 다행이에요.') if len(messages)==2 else proposal('MOVE',CAFE,'MOVE','ACCEPT',reply=retry_reply)
        return httpx.Response(200,json={'done':True,'done_reason':'stop','message':{'content':p.model_dump_json()}})
    with TestClient(create_app(tmp_path/'q.db',story_mode='director',provider=OllamaProvider(transport=httpx.MockTransport(handle)))) as c:
        r=c.post('/api/sessions',json={'world_id':'director_demo'}).json(); base='/api/sessions/'+r['state']['session_id'];h={'Authorization':'Bearer '+r['session_token']}
        body={'request_id':'a','expected_state_version':0,'message':'오늘 날씨가 좋네요.'}
        response=c.post(base+'/turns',headers=h,json=body); assert response.status_code==200
        result=response.json();assert len(calls)==2 and result['scene']['location_id']==LIBRARY
        assert result['messages'][1]['content']==('아, 오늘 날씨가 좋네요.' if retry_reply=='아, 오늘 날씨가 좋네요.' else '다른 이야기도 들려주세요.')
        assert c.post(base+'/turns',headers=h,json=body).json()==result and len(calls)==2


def test_repair_context_budget(game):
    s,b=game
    prompt=build_director_messages(b,s,'안녕하세요.',[],[])
    retry=build_repair_messages(prompt,'서윤이랑 이렇게 대화할 수 있어 다행이에요.','해요체',['self_as_partner'],4096)
    assert len(retry)==3 and sum(len(m['content'].encode('utf-8')) for m in retry)<=7168
    assert json.loads(retry[1]['content'])['latest_player_message']=='안녕하세요.'


REPLAY=json.loads((Path(__file__).parent/'fixtures/stage81_live_replay.json').read_text(encoding='utf-8'))

def replay_provider(rows):
    recorded={r['player']:r['proposal'] for r in rows if r['proposal'] is not None}
    def handle(req):
        messages=json.loads(req.content)['messages']
        text=json.loads(messages[1]['content'])['latest_player_message']
        # The source logs do not contain raw or repaired draft text. Use a neutral
        # safe candidate when presentation repair is requested, not a new action.
        p=proposal(reply='그렇군요. 말씀해 주셔서 감사해요.') if len(messages)>2 else DirectorProposal.model_validate(recorded[text])
        return httpx.Response(200,json={'done':True,'done_reason':'stop','message':{'content':p.model_dump_json()}})
    return OllamaProvider(transport=httpx.MockTransport(handle))


def test_replay_actual_19_turn_progress(tmp_path,monkeypatch):
    from app.services import director_smoke
    monkeypatch.setattr(director_smoke,'create_app',lambda path,story_mode:create_app(path,story_mode=story_mode,provider=replay_provider(REPLAY['director'])))
    out=tmp_path/'director.json';monkeypatch.setattr(sys,'argv',['director_smoke','--progress','--output',str(out)])
    assert director_smoke.main()==0
    d=json.loads(out.read_text(encoding='utf-8'))
    assert d['integration_passed'] and d['progress_passed'] and d['movement_exercised'] and d['invitation_accepted']
    assert d['initial_bond_awarded'] and d['repeat_guard_exercised'] and d['log_message_count']==38
    assert d['completed_events']==['event_01','event_02','event_03']
    assert d['dialogue_quality_summary']['checked_generated_turns']>0
    assert d['rows'][9]['state']['pending_actions'][0]['target_id']==CAFE
    assert d['rows'][10]['state']['location_id']==CAFE


def test_replay_actual_normal_route(tmp_path):
    result=run_route(tmp_path/'normal.db','NORMAL',provider=replay_provider(REPLAY['normal']))
    assert result['status']=='passed' and result['final_ending']=='NORMAL' and result['ending_replay_verified']

@pytest.mark.parametrize('ending,refuse,code',[('NORMAL','invite','character_declined'),('BAD','dating','character_declined'),('HAPPY','proposal','character_undecided')])
def test_ending_diagnostics_distinguish_real_reaction(tmp_path,ending,refuse,code):
    result=run_route(tmp_path/'r.db',ending,provider=mock_provider(refuse))
    assert result['status']=='not_exercised' and result['reason_code']==code
    assert result['dialogue_quality_summary']['checked_generated_turns']>0


def test_duplicate_named_location_with_explicit_id_still_blocked(game):
    s,b=game; b=b.model_copy(deep=True); b.locations[2].name=b.locations[1].name
    n,_,trace=decision((s,b),'같이 카페 갈래요?',proposal('INVITE',CAFE,'INVITE','ACCEPT'))
    assert not n.pending_actions and not trace['approved'] and trace['reason']=='ambiguous_target'

@pytest.mark.parametrize('kind,target,expected_code',[('INVITE',CAMPUS,'target_mismatch'),('INVITE',None,'target_missing'),('NONE',None,'action_classification')])
def test_smoke_blocker_target_vs_classification(game,kind,target,expected_code):
    s,b=game
    text='같이 달나라 갈래요?' if target is None else '같이 카페 갈래요?'
    n,_,trace=decision(game,text,proposal(kind,target,'INVITE','ACCEPT'))
    assert blocked_action([{'detail':trace}],'INVITE',n.model_dump())==expected_code


def test_smoke_blocker_score(game):
    s,b=game; s.relationships[CHAR].status='FRIENDS';s.relationships[CHAR].affection=s.relationships[CHAR].trust=65
    n,_,trace=decision(game,'저랑 사귀어 볼래요?',proposal('CONFESS',None,'CHAT','ACCEPT'))
    assert blocked_action([{'detail':trace}],'CONFESS',n.model_dump())=='relationship_score_unmet'


def test_authoritative_action_never_regenerated(tmp_path):
    calls=[]
    def handle(req):
        messages=json.loads(req.content)['messages'];calls.append(messages)
        assert len(messages)==2
        text=json.loads(messages[1]['content'])['latest_player_message']
        p=proposal('INVITE',None,'INVITE','ACCEPT',reply='你好') if '갈래' in text else proposal('MOVE',None,'MOVE',reply='你好')
        return httpx.Response(200,json={'done':True,'done_reason':'stop','message':{'content':p.model_dump_json()}})
    with TestClient(create_app(tmp_path/'x.db',story_mode='director',provider=OllamaProvider(transport=httpx.MockTransport(handle)))) as c:
        r=c.post('/api/sessions',json={'world_id':'director_demo'}).json();base='/api/sessions/'+r['state']['session_id'];h={'Authorization':'Bearer '+r['session_token']}
        for i,text in enumerate(['같이 카페 갈래요?','지금 카페로 이동할게요.']):
            r=c.post(base+'/turns',headers=h,json={'request_id':str(i),'expected_state_version':i,'message':text});assert r.status_code==200
        assert len(calls)==2 and r.json()['scene']['location_id']==CAFE and r.json()['messages'][1]['content']=='카페에 도착했어요.'


def test_non_korean_retry_rejects_recent_repetition(tmp_path):
    calls=[]; repeated='오늘도 이렇게 이야기할 수 있어서 기뻐요.'
    def handle(req):
        messages=json.loads(req.content)['messages'];calls.append(messages)
        p=proposal(reply=repeated if len(calls) in (1,3) else '你好')
        return httpx.Response(200,json={'done':True,'done_reason':'stop','message':{'content':p.model_dump_json()}})
    with TestClient(create_app(tmp_path/'x.db',story_mode='director',provider=OllamaProvider(transport=httpx.MockTransport(handle)))) as c:
        r=c.post('/api/sessions',json={'world_id':'director_demo'}).json();base='/api/sessions/'+r['state']['session_id'];h={'Authorization':'Bearer '+r['session_token']}
        for i in range(2):
            r=c.post(base+'/turns',headers=h,json={'request_id':str(i),'expected_state_version':i,'message':'오늘 날씨가 좋네요.'});assert r.status_code==200
        assert len(calls)==3 and r.json()['messages'][1]['content']=='그 이야기는 조금 더 나눠 봐요.'
