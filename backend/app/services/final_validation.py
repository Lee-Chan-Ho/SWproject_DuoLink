"""Cross-file final-story validation. Fail closed instead of repairing content."""
def validate_final_bundle(bundle):
    p=bundle.final_policy
    if bundle.world.scenario_id!='duolink_final':
        if p is not None: raise ValueError('final policy mixed into legacy scenario')
        return
    if p is None: raise ValueError('duolink_final requires story_policy.json')
    events={e.event_id:e for e in bundle.events};places={l.location_id:l for l in bundle.locations}
    mains=[eid for c in p.chapters for eid in c.main_events]
    if set(events)!=set(p.events) or set(places)!=set(p.places): raise ValueError('policy references differ from bundle inventory')
    if bundle.world.initial_event_id!=mains[0] or bundle.world.initial_location_id!='loc_classroom': raise ValueError('invalid final initial scene')
    for i,eid in enumerate(mains):
        if events[eid].prerequisites!=mains[i-1:i]: raise ValueError('main event chain cannot progress')
    earliest={'project_solution':3,'personal_meeting':5,'feelings_shared':6,'job_known':8,'graduated':11,'conflict':0,'future_agreed':16,'maintaining':13,'past_disclosed':6,'improved':0}
    for eid,rule in p.events.items():
        e=events[eid]
        if set(rule.outcomes)!={o.outcome_id for o in e.outcomes}: raise ValueError('outcome inventory differs from policy')
        if not set(rule.required_events)<=set(events): raise ValueError('unknown required final event')
        if any(not any(ch in p.places[l].chapters for l in e.allowed_locations) for ch in rule.chapters): raise ValueError('event has no usable place in its chapters')
        if rule.remote and any(p.places[l].mode!='remote' for l in e.allowed_locations): raise ValueError('remote sub-event uses co-present scene')
        if rule.kind=='main':
            i=mains.index(eid)
            if any(earliest[f]>i for o in rule.outcomes.values() for f in o.require): raise ValueError('event requires an unavailable future fact')
        for location in e.allowed_locations:
            if p.places[location].mode=='remote' and not rule.remote: raise ValueError('physical event mapped to remote-only place')
    # Main graph is linear, but location graph deliberately permits return trips.
    for ch in range(1,7):
        allowed={l for l,r in p.places.items() if ch in r.chapters}
        seen={next(iter(allowed))}
        while True:
            expanded=seen|{n for l in seen for n in places[l].neighbors if n in allowed}
            if expanded==seen: break
            seen=expanded
        if seen!=allowed: raise ValueError('chapter places disconnected')
    expected={'NORMAL':mains[13],'BAD':mains[6],'HAPPY':mains[17]}
    for ending in bundle.endings:
        if ending.conditions.completed_events!=[expected[ending.ending_id]] or ending.conditions.event_outcomes: raise ValueError('unreachable or inconsistent final ending prerequisite')
        if any(r.min_affection or r.min_trust or r.max_affection!=100 or r.max_trust!=100 for r in ending.conditions.relationships): raise ValueError('final ending score checks belong to pre-action policy')
    a=t=50
    for i,eid in enumerate(mains):
        if i==7 and min(a,t)<p.dating_threshold: raise ValueError('positive main path cannot reach confession threshold')
        if i==17 and min(a,t)<p.engaged_threshold: raise ValueError('positive main path cannot reach proposal threshold')
        reward=p.events[eid].outcomes[p.events[eid].positive].reward
        a=min(100,a+reward.affection);t=min(100,t+reward.trust)
    known_outcomes={o.outcome_id for e in events.values() for o in e.outcomes}
    for cg,rule in p.cgs.items():
        if not set(rule.events)<=set(events) or not set(rule.locations)<=set(places) or not set(rule.outcomes)<=known_outcomes: raise ValueError('invalid CG reference')
        if rule.ending and rule.events: raise ValueError('ending CG cannot masquerade as event CG')
    if not {'cg_confession','cg_normal_ending','cg_bad_ending','cg_happy_ending'}<=set(p.cgs):raise ValueError('missing required semantic CG')
    for key,ending in [('cg_normal_ending','NORMAL'),('cg_bad_ending','BAD'),('cg_happy_ending','HAPPY')]:
        if p.cgs[key].ending!=ending:raise ValueError('ending CG semantic mismatch')
    cg=p.cgs['cg_confession']
    if cg.events!=[mains[7]] or cg.outcomes!=['accepted'] or cg.locations!=['loc_park'] or cg.ending is not None:raise ValueError('confession CG requires actual park acceptance')
    required={'cg_first_meeting','cg_project_crisis','cg_confession','cg_future','cg_graduation','cg_normal_ending','cg_bad_ending','cg_happy_ending','cg_rain','cg_festival','cg_anniversary','cg_birthday'}
    if set(p.cgs)!=required: raise ValueError('unknown/missing scene CG')
    if p.appearance_id!='seoyoon_base_v1' or set(p.outfits)!={'outfit_casual','outfit_autumn','outfit_home','outfit_date','outfit_winter','outfit_graduation','outfit_office','outfit_proposal'}: raise ValueError('unregistered visual mapping')

def validate_final_state(bundle,state):
    if bundle.final_policy is None: return
    from app.schemas.final_state import FinalGameState
    if not isinstance(state,FinalGameState): raise ValueError('final internal state missing')
    p=bundle.final_policy
    if set(state.story.event_status)!=set(p.events): raise ValueError('stored event inventory changed')
    if any(k not in p.events or v not in p.events[k].outcomes for k,v in state.story.event_results.items()): raise ValueError('invalid stored event result')
    active=state.story.active_event_id
    if active and (p.events[active].kind!='main' or p.events[active].chapter!=state.final_story.chapter): raise ValueError('stored chapter/active main mismatch')
