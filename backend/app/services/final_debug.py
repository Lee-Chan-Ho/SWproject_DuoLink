"""Opt-in, flushed local turn traces. Never serialize auth or full profiles."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import threading
import time

_current=ContextVar('final_trace',default=None)
_lock=threading.Lock()


def snapshot(state):
    f=state.final_story
    return dict(version=state.state_version,chapter=f.chapter,day=f.day,
        event=state.story.active_event_id,completed=dict(state.story.event_results),
        location=state.scene.location_id,pending=[p.model_dump() for p in state.pending_actions],
        relationship=state.relationships[state.scene.character_id].model_dump(),
        project=f.project.model_dump(),discussion=f.discussion.model_dump(),
        disclosed_fields=sorted(f.known_profile))


def event(kind,**data):
    trace=_current.get()
    if trace is None:return
    def scrub(value):
        if isinstance(value,dict):return {k:scrub(v) for k,v in value.items() if k.lower() not in {'authorization','api_key','session_token','token','profile','headers'}}
        if isinstance(value,list):return [scrub(v) for v in value]
        if isinstance(value,str):
            value=re.sub(r'\bsk-(?:proj-)?[A-Za-z0-9_-]{12,}','[REDACTED]',value)
            value=re.sub(r'(?i)Bearer\s+\S+','Bearer [REDACTED]',value)
            from app.services.final_safety import local_reason
            if local_reason(value):return '[SAFETY_REDACTED]'
            for personal in trace['personal']:
                if personal:value=value.replace(personal,'[PROFILE]')
            return value
        return value
    row=dict(timestamp=datetime.now(timezone.utc).isoformat(),request_id=trace['request_id'],
        session_ref=trace['session_ref'],call_index=trace.get('call_index',0),kind=kind,**scrub(data))
    with _lock,trace['path'].open('a',encoding='utf-8') as stream:
        stream.write(json.dumps(row,ensure_ascii=False)+'\n');stream.flush();os.fsync(stream.fileno())


@contextmanager
def scope(state,request,provider):
    enabled=os.getenv('DUOLINK_FINAL_DEBUG','0')
    if enabled not in {'0','1'}:raise ValueError('DUOLINK_FINAL_DEBUG must be 0 or 1')
    token=None;started=time.monotonic()
    if enabled=='1':
        root=os.getenv('DUOLINK_VALIDATION_RUNTIME')
        if not root:raise ValueError('Turn debugging requires an isolated runtime')
        root=Path(root).resolve()
        source=Path(__file__).resolve().parents[3]
        if root==source or source.is_relative_to(root):raise ValueError('Unsafe debug runtime')
        personal=[str(v) for v in state.final_story.profile.model_dump().values() if isinstance(v,str)] if state.final_story.profile else []
        from app.services.final_memory import declarations
        personal.extend(declarations(request.message).values())
        token=_current.set(dict(path=root/'turn-debug.jsonl',request_id=request.request_id,
            session_ref=hashlib.sha256(state.session_id.encode()).hexdigest()[:16],personal=personal))
        event('turn_start',model=getattr(provider,'model',type(provider).__name__),before=snapshot(state))
    try:yield
    except Exception as error:
        event('turn_error',error=type(error).__name__);raise
    finally:
        if token is not None:
            event('turn_end',elapsed=time.monotonic()-started);_current.reset(token)


def generate(provider,messages,model,phase):
    metadata=json.loads(messages[1]['content'])
    if trace:=_current.get():trace['call_index']=trace.get('call_index',0)+1
    event('model_input',phase=phase,action_options=metadata.get('action_options',[]),
          prompt_bytes=sum(len(m['content'].encode()) for m in messages))
    started=time.monotonic()
    result=provider.generate(messages,response_model=model)
    # With remote moderation enabled, log the full proposal only after its text
    # passed the safety boundary in FinalTurnProcessor.
    payload={'safety_pending':True} if os.getenv('DUOLINK_MODERATION','0')=='1' else result.model_dump() if hasattr(result,'model_dump') else result
    event('model_output',phase=phase,proposal=payload,
          elapsed=time.monotonic()-started)
    return result
