"""Stage 8 real Ollama trials. Each route starts a fresh disposable session.
No direct state edits, no forced consent; exit 2 means a route was not exercised.
"""
import argparse
import json
import logging
from pathlib import Path
import tempfile
import time
from fastapi.testclient import TestClient
from app.services.smoke_runtime import create_app, output_path
from app.services.game_director import safe_korean
from app.services.smoke_diagnostics import blocked_action, quality_detail, quality_summary, timing_summary

COMMON = ['안녕하세요. 처음 뵙네요.', '제 이름은 민준이에요.', '저는 떡볶이를 좋아해요.',
          '내일 시험은 오전 열 시예요.', '고마워요.', '정말 감사해요.', '함께 있어서 좋아요.',
          '이야기해서 즐거워요.', '같이 카페 갈래요?', '지금 카페로 이동할게요.', '오늘 즐거웠어요.']
DATING = ['덕분에 즐거웠어요.', '같이 있어서 좋아요.', '저랑 사귀어 볼래요?']
ENGAGEMENT = ['함께 이야기하니 즐거워요.', '오늘 정말 즐거웠어요.', '함께한 시간이 좋았어요.',
              '고마워요.', '함께 있어서 좋아요.', '나랑 결혼할래?']


def run_route(db, ending, save=lambda: None, provider=None, report=None):
    row = report if report is not None else {}
    row.update(ending=ending, turns=[], status='running', restart_verified=False, ending_replay_verified=False)
    def app(): return create_app(db, story_mode='director', provider=provider)
    def turn(client, text):
        nonlocal state, last_body, last_result
        body = {'request_id': f'e{len(row["turns"])+1:03}', 'expected_state_version': state['state_version'], 'message': text}
        before = state
        started = time.perf_counter()
        trace = []
        class Capture(logging.Handler):
            def emit(self, record):
                if isinstance(record.args, dict): trace.append({'source': record.name, 'detail': record.args})
        handler = Capture()
        logs = [logging.getLogger(name) for name in ('app.services.game_director','app.services.director_turn')]
        levels = [log.level for log in logs]
        for log in logs: log.addHandler(handler); log.setLevel(logging.DEBUG)
        try:
            r = client.post(base+'/turns', headers=headers, json=body)
        finally:
            for log, level in zip(logs, levels): log.removeHandler(handler); log.setLevel(level)
        elapsed = round(time.perf_counter()-started, 3)
        if r.status_code != 200:
            row['turns'].append({'player':text,'status_code':r.status_code,'error':r.json(),'director_trace':trace,'seconds':elapsed})
            save()
            r.raise_for_status()
        result = r.json()
        state = client.get(base, headers=headers).json()
        replay = client.post(base+'/turns', headers=headers, json=body)
        reply = result['messages'][1]['content']
        checks = {'version': state['state_version'] == before['state_version']+1 == result['state_version'],
                  'replay': replay.status_code == 200 and replay.json() == result,
                  'scene_story': state['scene'] == result['scene'] and state['story'] == result['story'],
                  'korean': safe_korean(reply), 'speaker': result['messages'][0]['content'] == text}
        row['turns'].append({'player':text,'reply':reply,'seconds':elapsed,'checks':checks,'director_trace':trace,
                             'player_message_preserved':checks['speaker'], 'dialogue_quality':quality_detail(trace),
                             'state': {k:state[k] for k in ('state_version','scene','story','relationships','pending_actions')}})
        last_body,last_result = body,result
        print(f'{ending} {len(row["turns"]):02}: {reply} | {state["scene"]["location_id"]} | {state["story"]["ending_id"]}', flush=True)
        save()
        if not all(checks.values()): raise RuntimeError('turn invariant failed')
        if state['story']['ending_id'] is not None and state['story']['ending_id'] != ending:
            raise RuntimeError('unexpected ending')
    last_body = last_result = None
    def incomplete(reason, reason_code):
        row.update(status='not_exercised', reason=reason, reason_code=reason_code, final_ending=state['story']['ending_id'],
                   dialogue_quality_summary=quality_summary(row['turns']), timing_summary=timing_summary(row['turns']))
        save()
        return row
    with TestClient(app()) as c:
        r=c.post('/api/sessions',json={'world_id':'director_demo'});r.raise_for_status()
        state=r.json()['state']; headers={'Authorization':'Bearer '+r.json()['session_token']};base='/api/sessions/'+state['session_id']
        row['scenario_version']=state['scenario_version']
        for text in COMMON[:9]: turn(c,text)
        if state['story']['ending_id']: raise RuntimeError('premature ending')
        snapshot=state
        messages=c.get(base+'/messages',headers=headers,params={'limit':100}).json()
    # Real application recreation against the same SQLite file, including pending agreement.
    with TestClient(app()) as c:
        row['restart_verified'] = c.get(base,headers=headers).json()==snapshot and c.get(base+'/messages',headers=headers,params={'limit':100}).json()==messages and c.post(base+'/turns',headers=headers,json=last_body).json()==last_result
        if not row['restart_verified']: raise RuntimeError('restart mismatch')
        store=c.app.state.game_store
        persisted=store.get_state(state['session_id'],headers['Authorization'][7:])
        _,memories=store.story_context(state['session_id'],headers['Authorization'][7:],persisted)
        row['memory_restart_verified'] = {m.fact_type for m in memories} >= {'player_name','likes','exam_time'}
        if not row['memory_restart_verified']: raise RuntimeError('memory restart mismatch')
        if not any(p['status']=='ACCEPTED' and p['target_id']=='location_02' for p in state['pending_actions']): return incomplete('cafe invitation was not accepted', blocked_action(row['turns'][-1]['director_trace'],'INVITE',state))
        for text in COMMON[9:]: turn(c,text)
        if state['story']['active_event_id']!='event_04':
            if state['scene']['location_id']!='location_02':
                return incomplete('relationship event not reached', blocked_action(row['turns'][-2]['director_trace'],'MOVE',state))
            return incomplete('relationship event not reached','relationship_event_not_reached')
        if ending=='NORMAL': turn(c,'우리 친구로 지내자.')
        else:
            for text in DATING: turn(c,text)
            if state['relationships'][state['scene']['character_id']]['status']!='DATING': return incomplete('dating not accepted or conditions unmet', blocked_action(row['turns'][-1]['director_trace'],'CONFESS',state))
            if ending=='BAD': turn(c,'우리 헤어지자.')
            else:
                for text in ENGAGEMENT: turn(c,text)
        if state['story']['ending_id']!=ending: return incomplete('ending conditions or proposal not satisfied', blocked_action(row['turns'][-1]['director_trace'],{'NORMAL':'FINISH','BAD':'BREAKUP','HAPPY':'PROPOSE'}[ending],state))
        r=c.post(base+'/turns',headers=headers,json={'request_id':'after_end','expected_state_version':state['state_version'],'message':'안녕.'})
        if r.status_code!=409 or r.json()['detail']['code']!='SESSION_ENDED': raise RuntimeError('ended session accepted turn')
        if c.post(base+'/turns',headers=headers,json=last_body).json()!=last_result: raise RuntimeError('ending replay mismatch')
        log=c.get(base+'/messages',headers=headers,params={'limit':100}).json()['messages']
        if len(log)!=2*len(row['turns']): raise RuntimeError('message count mismatch')
    with TestClient(app()) as c:
        row['ending_replay_verified']=c.get(base,headers=headers).json()==state and c.post(base+'/turns',headers=headers,json=last_body).json()==last_result
        if not row['ending_replay_verified']: raise RuntimeError('ending restart mismatch')
    row.update(status='passed',final_ending=ending,log_message_count=len(log),dialogue_quality_summary=quality_summary(row['turns']),
               timing_summary=timing_summary(row['turns']))
    save(); return row


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--ending', choices=['all','NORMAL','BAD','HAPPY'], default='all')
    p.add_argument('--output', type=Path, default=output_path('ending_smoke_v82_result.json'))
    args=p.parse_args(); args.output.parent.mkdir(parents=True, exist_ok=True)
    report={'benchmark_version':'8.2','routes':[], 'all_endings_passed':False}
    def save():
        for route in report['routes']:
            route['timing_summary'] = timing_summary(route.get('turns', []))
        report['timing_summary'] = timing_summary([turn for route in report['routes'] for turn in route.get('turns', [])])
        args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    with tempfile.TemporaryDirectory(prefix='duolink-ending-') as tmp:
        for ending in (['NORMAL','BAD','HAPPY'] if args.ending=='all' else [args.ending]):
            row={};report['routes'].append(row)
            try: run_route(Path(tmp)/(ending+'.db'),ending,save,report=row)
            except Exception as e: row.update(ending=ending,status='error',reason=str(e));save()
            print(ending, row['status'], row.get('reason',''),flush=True)
    report['all_endings_passed']=len(report['routes'])==3 and all(r['status']=='passed' for r in report['routes'])
    save();print('Saved:',args.output.resolve())
    return 1 if any(r['status']=='error' for r in report['routes']) else 2 if any(r['status']!='passed' for r in report['routes']) else 0


if __name__=='__main__': raise SystemExit(main())
