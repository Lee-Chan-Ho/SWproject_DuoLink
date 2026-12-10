"""Engine-owned scene semantics, separate from strict public/media DTOs."""
import hashlib
from datetime import date,timedelta
from app.services.final_director import main_ids
from app.services.final_guidance import event_situation


def final_scene(state,bundle,*,generation_enabled=False):
    f=state.final_story;p=bundle.final_policy;ending=state.story.ending_id
    eid=f.last_event_id if f.last_scene_version==state.state_version else state.story.active_event_id
    outcome=f.last_outcome if f.last_scene_version==state.state_version else None
    cg=None
    for key,rule in p.cgs.items():
        if state.scene.location_id not in rule.locations:continue
        if ending:
            if rule.ending==ending:cg=key;break
        elif rule.ending is None and eid in rule.events and (not rule.outcomes or outcome in rule.outcomes):cg=key;break
    if cg=='cg_confession' and state.relationships[state.scene.character_id].status not in {'DATING','ENGAGED'}:cg=None
    if f.remote:cg=None
    m=main_ids(bundle);month=(date(2026,9,2)+timedelta(days=f.day)).month
    outfit='outfit_home' if f.remote else 'outfit_proposal' if ending=='HAPPY' else 'outfit_graduation' if eid in m[11:13] else 'outfit_office' if state.scene.location_id=='loc_office' else 'outfit_winter' if month in {12,1,2} else 'outfit_autumn' if month in {10,11} else 'outfit_casual'
    raw='|'.join(map(str,[state.session_id,state.scenario_digest,state.state_version,state.scene.revision,eid,ending,cg,f.remote]))
    generation_allowed = bool(generation_enabled and not f.remote and not ending and eid not in {
        None, 'event_01_first_meeting', 'event_05_presentation',
    })
    return dict(character_id=state.scene.character_id,appearance_id=p.appearance_id,outfit_id=outfit,emotion=state.scene.emotion,pose_id=None,location_id=state.scene.location_id,time_of_day='night' if f.remote else 'afternoon',event_id=eid,ending_id=ending,generation_allowed=generation_allowed,cg_id=cg,remote=f.remote,asset_status='UNAPPROVED_MAPPING_ONLY',context_id=hashlib.sha256(raw.encode()).hexdigest(),state_version=state.state_version,scene_revision=state.scene.revision)


def story_context(state,bundle):
    f=state.final_story;p=bundle.final_policy;char=next(c for c in bundle.characters if c.character_id==state.scene.character_id)
    active=next((e for e in bundle.events if e.event_id==state.story.active_event_id),None)
    ready=active is not None and state.scene.location_id in active.allowed_locations
    event=None if active is None else dict(id=active.event_id,ready_at_location=ready,allowed_locations=active.allowed_locations)
    if ready:event.update(title=active.title,intro=event_situation(state,active,bundle),outcomes=[o.outcome_id for o in active.outcomes])
    fixed=dict(name=char.name,age=char.age,occupation=char.occupation,personality=char.personality,speech_style=char.speech_style[state.relationships[char.character_id].status])
    if f.facts.get('past_disclosed'):fixed['disclosed_past']='2학년 때 약 1년 교제 후 반복된 약속 위반과 소통 부족으로 이별했다.'
    return dict(character=fixed,chapter=f.chapter,day=f.day,event=event,scene=state.scene.model_dump(),relationship=state.relationships[char.character_id].model_dump(),disclosed_player=dict(f.known_profile),confirmed_facts=dict(f.facts),completed_events=dict(state.story.event_results),pending=[x.model_dump() for x in state.pending_actions],shared_promises={k:v.model_dump() for k,v in f.promises.items()},allowed_actions=sorted(__import__('app.schemas.final_policy',fromlist=['ACTIONS']).ACTIONS))


def final_snapshot(state,bundle,*,generation_enabled=False):
    f=state.final_story
    return dict(opening_reply=f.opening_reply,chapter_title=next(c.title for c in bundle.final_policy.chapters if c.number==f.chapter),location_name=next(l.name for l in bundle.locations if l.location_id==state.scene.location_id),character_name=next(c.name for c in bundle.characters if c.character_id==state.scene.character_id),situation=event_situation(state,next((e for e in bundle.events if e.event_id==state.story.active_event_id),None),bundle),session_id=state.session_id,state_version=state.state_version,scenario_version=state.scenario_version,scenario_digest=state.scenario_digest,profile=f.profile.model_dump() if f.profile else None,chapter=f.chapter,day=f.day,ever_dated=f.ever_dated,known_profile=dict(f.known_profile),confirmed_facts=dict(f.facts),event_results=dict(state.story.event_results),reward_receipts=list(f.reward_ledger),future_records=list(f.future_records),relationship_attempts=list(f.relationship_attempts),promises={k:v.model_dump() for k,v in f.promises.items()},scene_mapping=final_scene(state,bundle,generation_enabled=generation_enabled),story_context=story_context(state,bundle))
