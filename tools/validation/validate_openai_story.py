"""Prepared-input live API route. Opt-in only; never loads credentials or edits DB state.

Run against a separately approved isolated OpenAI server. Default is a dry plan.
This is not an unguided human-play evaluation or a full React input test.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import uuid
import httpx

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'backend'),str(ROOT/'backend/tests_support')]


class LiveFlow:
    def __init__(self,base,output,ending,max_turns,max_requests,usage_log):
        from app.services.scenario_loader import ScenarioRegistry
        self.bundle=ScenarioRegistry(ROOT/'game_data/scenarios').get('duolink_final')
        self.client=httpx.Client(base_url=base,timeout=180,trust_env=False,follow_redirects=False)
        self.output=output;self.turns=0;self.calls=0;self.max_turns=max_turns;self.max_requests=max_requests;self.usage_log=usage_log
        self.start_line=len(usage_log.read_text('utf-8').splitlines())
        data=self.client.post('/api/sessions',json={'world_id':'duolink_final','profile':{'name':'검증플레이어'}})
        data.raise_for_status();data=data.json();self.sid=data['state']['session_id'];self.headers={'Authorization':'Bearer '+data['session_token']}
        self.trace=[];self.ending=ending

    def get(self):
        response=self.client.get('/api/sessions/'+self.sid,headers=self.headers);response.raise_for_status();return response.json()

    def snapshot(self):
        response=self.client.get('/api/sessions/'+self.sid+'/final',headers=self.headers);response.raise_for_status();return response.json()

    def usage(self):
        rows=[json.loads(line) for line in self.usage_log.read_text('utf-8').splitlines()[self.start_line:]]
        return [r for r in rows if r.get('kind')=='provider_usage']

    def turn(self,text,_test_proposal=None):
        # The test proposal argument is intentionally discarded. Only a real text
        # request is sent; the server obtains its own actual model proposal.
        if self.turns>=self.max_turns or len(self.usage())+2>self.max_requests:
            raise RuntimeError('approved turn/model-call budget reached')
        before=self.get();started=time.monotonic()
        body=dict(request_id='live_'+uuid.uuid4().hex,expected_state_version=before['state_version'],message=text)
        response=self.client.post('/api/sessions/'+self.sid+'/turns',headers=self.headers,json=body)
        self.turns+=1
        row=dict(turn=self.turns,input=text,http_status=response.status_code,elapsed=time.monotonic()-started,
            before=before,response=response.json(),after=self.get(),snapshot=self.snapshot(),model_calls=len(self.usage()))
        self.trace.append(row);self.output.write_text(json.dumps(self.trace,ensure_ascii=False,indent=2)+'\n','utf-8')
        response.raise_for_status();return row['after']

    def ended(self,ending):
        state=self.get()
        if state['story']['ending_id']!=ending:raise RuntimeError('expected ending not reached')
        messages=[];cursor=None
        while True:
            query={'limit':100}
            if cursor:query['before_id']=cursor
            response=self.client.get('/api/sessions/'+self.sid+'/messages',headers=self.headers,params=query)
            response.raise_for_status();page=response.json();messages=page['messages']+messages;cursor=page['next_before_id']
            if cursor is None:break
        response=self.client.post('/api/sessions/'+self.sid+'/turns',headers=self.headers,
            json={'request_id':'ended_'+uuid.uuid4().hex,'expected_state_version':state['state_version'],'message':'다시 이야기해요.'})
        if response.status_code!=409 or response.json()['detail']['code']!='SESSION_ENDED' or self.get()!=state:
            raise RuntimeError('ended session protection failed')
        (self.output.parent/(ending+'-log.json')).write_text(json.dumps(messages,ensure_ascii=False,indent=2)+'\n','utf-8')
        (self.output.parent/(ending+'-usage.json')).write_text(json.dumps(self.usage(),ensure_ascii=False,indent=2)+'\n','utf-8')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base-url',default='http://127.0.0.1:8000')
    p.add_argument('--ending',choices=['NORMAL','BAD','HAPPY'],required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--usage-log',type=Path)
    p.add_argument('--max-turns',type=int,default=120)
    p.add_argument('--max-model-calls',type=int,default=240)
    p.add_argument('--approved-paid-run',action='store_true')
    a=p.parse_args()
    if not a.approved_paid_run:
        print(json.dumps(dict(mode='DRY_PLAN',ending=a.ending,max_turns=a.max_turns,max_model_calls=a.max_model_calls,
            recommendation_used=False,requires='new approval for paid API transmission, budget and isolated runtime; no request sent')))
        return
    if not a.base_url.startswith(('http://127.0.0.1:','http://localhost:')):p.error('isolated local server required')
    if not 1<=a.max_turns<=120 or not 1<=a.max_model_calls<=240:p.error('budget outside supported bounds')
    if not a.usage_log or not a.usage_log.is_file():p.error('isolated flushed usage log required for call cap')
    a.output.mkdir(parents=True,exist_ok=False)
    from story_s3_routes import StoryRoute
    flow=LiveFlow(a.base_url,a.output/(a.ending+'-trace.json'),a.ending,a.max_turns,a.max_model_calls,a.usage_log)
    try:StoryRoute(flow,a.ending,all_subs=False).run()
    finally:flow.client.close()


if __name__=='__main__':main()
