"""Narration describes approved transitions; it never authorizes a transition.

The legacy message/TTS contract stays PLAYER/CHARACTER. The opt-in timeline
merges this separate ledger with those messages using stable ordering keys.
"""
from typing import Literal
from datetime import date,timedelta
from pydantic import Field
from app.schemas.game import StrictModel


class TimelineEntry(StrictModel):
    order: int = Field(ge=0)
    turn_id: str
    kind: Literal['PLAYER', 'CHARACTER', 'NARRATION']
    content: str


class TimelinePage(StrictModel):
    session_id: str
    state_version: int = Field(ge=0)
    entries: list[TimelineEntry]
    next_before: int | None


def story_date(day):
    # Same authored calendar anchor as the existing final-game screen. No
    # wall-clock time or invented duration is added to the story.
    value=date(2026,9,2)+timedelta(days=day)
    return f'{value.year}년 {value.month}월 {value.day}일'


# Authored opportunities at their actual locations, not completed outcomes.
# Arrival introduces a scene; it does not perform work or decide a relationship.
INTRODUCTIONS = {
    'event_03_first_project': ({'loc_library','loc_cafe'}, '두 사람 앞에 모아 온 자료가 펼쳐졌다. 함께 준비할 첫 과제가 기다리고 있었다.'),
    'event_04_project_crisis': ({'loc_library'}, '발표 자료를 살펴보던 중 내용과 디자인이 어긋나는 부분이 눈에 들어왔다.'),
    'event_05_presentation': ({'loc_classroom'}, '준비한 자료와 함께 강의실의 발표 순서를 기다리는 장면이 시작되었다.'),
    'event_06_personal_meeting': ({'loc_festival','loc_cafe','loc_park'}, '팀 프로젝트를 마친 뒤, 과제 밖의 이야기를 나눌 시간이 찾아왔다.'),
    'event_09_job_offer': ({'loc_cafe'}, '서윤에게 디자인 회사의 합격 소식을 이야기할 기회가 찾아왔다.'),
    'event_12_graduation': ({'loc_campus'}, '마지막 학기의 졸업식이 열리는 캠퍼스가 두 사람을 맞았다.'),
    'event_16_anniversary': ({'loc_cafe','loc_park'}, '함께한 시간을 돌아볼 기념일의 이야기가 시작되었다.'),
}


def transition_cues(old, new, bundle=None):
    if getattr(new, 'world_id', None) != 'duolink_final':
        return []
    a, b = old.final_story, new.final_story
    cues = []
    if b.narration_mood == 'QUIET_PAUSE':
        cues.append('잠시 대화 사이로 조용한 여백이 흘렀다.')
    current_event_id=new.story.active_event_id
    intro=INTRODUCTIONS.get(current_event_id)
    entered=old.story.active_event_id!=current_event_id or old.scene.location_id!=new.scene.location_id
    intro_text=intro[1] if intro and entered and not b.remote and new.scene.location_id in intro[0] else None
    if not a.facts.get('project_solution') and b.facts.get('project_solution'):
        cues.append('두 사람은 함께 발표 자료를 손보고 수정한 내용을 나란히 살펴보았다.')
    for eid, record in b.progression.items():
        prior = a.progression.get(eid)
        if record.phase == 'PERFORMING' and (not prior or prior.phase != 'PERFORMING'):
            cues.append('준비한 자료를 펼치고 두 사람은 발표에 참여했다.')
    completed = [eid for eid, status in new.story.event_status.items() if status == 'COMPLETED' and old.story.event_status.get(eid) != 'COMPLETED']
    for eid in completed:
        title = next((e.title for e in bundle.events if e.event_id == eid), None) if bundle else None
        cues.append(f'「{title}」의 한 장면이 마무리되었다.' if title else '함께한 한 장면이 마무리되었다.')
    previous = old.relationships[old.scene.character_id].status
    current_relationship = new.relationships[new.scene.character_id].status
    if previous != current_relationship and current_relationship in {'DATING', 'ENGAGED', 'BROKEN_UP'}:
        cues.append({'DATING': '서로의 마음을 확인한 두 사람은 연인으로 새로운 이야기를 시작했다.', 'ENGAGED': '서로의 뜻을 확인한 약속이 두 사람의 미래로 이어졌다.', 'BROKEN_UP': '두 사람은 연인으로 함께한 시간에 마침표를 찍었다.'}[current_relationship])
    if b.day != a.day:
        cues.append(f'시간이 흘러 {story_date(b.day)}의 장면으로 이야기가 이어졌다.')
    if old.scene.location_id != new.scene.location_id:
        place = next((p.name for p in bundle.locations if p.location_id == new.scene.location_id), None) if bundle else None
        cues.append(f'두 사람의 이야기는 {place}에서 이어졌다.' if place and not b.remote else '장면이 바뀌고 두 사람은 각자의 공간에서 연락을 이어 갔다.' if b.remote else '합의한 이동을 마치고 새로운 장소에서 이야기가 이어졌다.')
    if a.chapter != b.chapter:
        cues.append('두 사람의 이야기에 새로운 장이 시작되었다.')
    if intro_text:
        cues.append(intro_text)
    if bundle and old.story.active_event_id!=current_event_id and current_event_id:
        from app.services.final_guidance import route_description
        event=next((e for e in bundle.events if e.event_id==current_event_id),None)
        route=route_description(new,bundle,event)
        if route:cues.append(route)
    if new.story.ending_id and not old.story.ending_id:
        cues.append({'NORMAL': '마지막 학기를 지나 각자의 길로 향하는 두 사람의 이야기가 끝을 맺었다.', 'BAD': '함께한 추억을 남긴 채 두 사람의 이야기가 끝을 맺었다.', 'HAPPY': '함께할 미래를 약속하며 두 사람의 이야기가 끝을 맺었다.'}[new.story.ending_id])
    return list(dict.fromkeys(cues))[-12:]


def timeline(store, session_id, token, limit=60, before=None):
    from app.schemas.final_state import FinalGameState
    from app.database.store import SessionNotFound
    from app.schemas.state_codec import restore_state
    with store.connection() as db:
        db.execute('BEGIN')
        state = restore_state(store._authorized(db, session_id, token)['state_json'])
        if not isinstance(state, FinalGameState):
            raise SessionNotFound(session_id)
        rows = db.execute('''SELECT ordering,turn_id,kind,content FROM (
            SELECT message_id*100 AS ordering,turn_id,speaker AS kind,content FROM chat_messages WHERE session_id=?
            UNION ALL SELECT ordering,turn_id,'NARRATION',content FROM story_narrations WHERE session_id=?
        ) WHERE (? IS NULL OR ordering < ?) ORDER BY ordering DESC LIMIT ?''',
            (session_id, session_id, before, before, limit + 1)).fetchall()
    more = len(rows) > limit
    entries = [TimelineEntry(order=r['ordering'], turn_id=r['turn_id'], kind=r['kind'], content=r['content']) for r in reversed(rows[:limit])]
    return TimelinePage(session_id=session_id, state_version=state.state_version, entries=entries, next_before=entries[0].order if entries and more else None)
