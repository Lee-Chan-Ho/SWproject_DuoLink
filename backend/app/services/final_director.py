"""Validated final-story transitions. Legacy director and score rules are untouched."""
import hashlib,logging,re
from datetime import date,timedelta
from app.schemas.final_state import FinalGameState,FinalProposal,SharedPromise
from app.schemas.game import PendingAction
from app.services.final_resolver import resolve_final
from app.services.director_conditions import conditions_met
from app.services.game_director import safe_dialogue,safe_korean

logger=logging.getLogger(__name__)

def main_ids(bundle):return [eid for c in bundle.final_policy.chapters for eid in c.main_events]
def complete_ids(s):return {k for k,v in s.story.event_status.items() if v=='COMPLETED'}

def clamp_reward(s,reward):
    rel=s.relationships[s.scene.character_id]
    before=(rel.affection,rel.trust)
    rel.affection=max(0,min(100,rel.affection+reward.affection));rel.trust=max(0,min(100,rel.trust+reward.trust))
    if max(reward.affection,reward.trust)>0 and (rel.affection,rel.trust)!=before:s.final_story.progress_epoch+=1

def advance_day(s,day):
    f=s.final_story;f.day=max(f.day,day)
    for pending in list(s.pending_actions):
        record=f.promises.get(pending.action_id)
        if record and record.deadline<f.day:
            record.status='EXPIRED';s.pending_actions.remove(pending)

def reward_once(s,bundle,eid,outcome):
    f=s.final_story;rule=bundle.final_policy.events[eid];o=rule.outcomes[outcome]
    key=eid+':'+outcome
    if any(x.startswith(eid+':') for x in f.reward_ledger):return False
    group=o.reward_group
    if eid==main_ids(bundle)[5] and outcome=='met' and s.scene.location_id=='loc_festival':group='festival'
    if group is None or group not in f.reward_groups:clamp_reward(s,o.reward)
    f.reward_ledger.append(key)
    if group and group not in f.reward_groups:f.reward_groups.append(group)
    return True

def finish_event(s,bundle,eid,outcome):
    f=s.final_story;p=bundle.final_policy;rule=p.events[eid]
    if s.story.event_status[eid]=='COMPLETED':return False
    if not reward_once(s,bundle,eid,outcome):return False
    advance_day(s,rule.day)
    if rule.birthday_scene:
        current=date(2026,9,2)+timedelta(days=f.day);birthday=date(current.year,5,17)
        if birthday<current:birthday=date(current.year+1,5,17)
        advance_day(s,(birthday-date(2026,9,2)).days)
    s.story.event_status[eid]='COMPLETED';s.story.event_results[eid]=outcome
    f.facts.update(rule.outcomes[outcome].flags)
    if min(rule.outcomes[outcome].reward.affection,rule.outcomes[outcome].reward.trust)<0:
        f.faults['event:'+eid]=outcome
        if f.facts.get('conflict'):f.facts['improved']=False
    f.last_event_id=eid;f.last_outcome=outcome;f.last_scene_version=s.state_version
    if s.story.active_event_id==eid:s.story.active_event_id=None
    return True

def activate_next(s,bundle):
    if s.story.ending_id or s.story.active_event_id:return
    for eid in main_ids(bundle):
        if s.story.event_status[eid]!='COMPLETED':
            e=next(x for x in bundle.events if x.event_id==eid)
            if all(p in complete_ids(s) for p in e.prerequisites):
                f=s.final_story;f.chapter=bundle.final_policy.events[eid].chapter
                s.story.active_event_id=eid;s.story.event_status[eid]='ACTIVE'
            return

def finish_story(s,bundle,ending):
    entry=next(e for e in bundle.endings if e.ending_id==ending)
    if not conditions_met(s,entry.conditions):raise ValueError('validated ending conditions inconsistent')
    if s.story.active_event_id:
        s.final_story.interrupted_event=s.story.active_event_id
        s.story.event_status[s.story.active_event_id]='LOCKED';s.story.active_event_id=None
    s.story.ending_id=ending
    for x in s.pending_actions:
        if x.action_id in s.final_story.promises:s.final_story.promises[x.action_id].status='CANCELLED'
    s.pending_actions.clear()
    s.final_story.last_scene_version=s.state_version

def promote(s,bundle):
    f=s.final_story;rel=s.relationships[s.scene.character_id];m=main_ids(bundle)
    if rel.status=='NEW' and m[0] in complete_ids(s) and min(rel.affection,rel.trust)>=50 and f.progress_epoch>0:rel.status='ACQUAINTED'
    if rel.status=='ACQUAINTED' and m[2] in complete_ids(s) and min(rel.affection,rel.trust)>=bundle.final_policy.friends_threshold:rel.status='FRIENDS'

class FinalDirector:
    def apply(self,state,request,bundle,proposal,history=(),diagnostics=None):
        proposal=FinalProposal.model_validate(proposal.model_dump())
        if not isinstance(state,FinalGameState):raise ValueError('final state required')
        s=state.model_copy(deep=True);s.state_version+=1;f=s.final_story;f.turn_index+=1
        rel=s.relationships[s.scene.character_id];p=bundle.final_policy;m=main_ids(bundle);char=s.scene.character_id
        if s.story.ending_id:return s,'이미 이야기가 끝났어요.'
        action=resolve_final(state,bundle,request.message,proposal,history);kind=action['type'];target=action['target']
        from app.services.final_project import PREP_EVENT, TEAM_EVENT, project_input, update_project
        from app.services.final_resolver import matches
        project_change = set()
        if kind in {'NONE', 'EVENT'} and action['reason'] != 'untrusted_context':
            evidence = project_input(state, request.message, history)
            if proposal.discussion:
                from app.services.final_discussion import apply_player
                project_change,discussion_notes=apply_player(s,bundle,proposal.discussion,request.message,request.request_id,proposal.character_reaction,history)
            else:
                project_change = update_project(s, evidence, proposal, request.request_id)
            for event_id, field in ((TEAM_EVENT, 'roles'), (PREP_EVENT, 'topic')):
                if state.story.active_event_id != event_id:
                    continue
                event = next(event for event in bundle.events if event.event_id == event_id)
                if field in project_change and state.scene.location_id in event.allowed_locations:
                    kind, target = 'EVENT', event_id
                    action = dict(type=kind, target=target, outcome=p.events[event_id].positive, reason='confirmed_project_agreement')
                elif kind == 'EVENT' and target == event_id and (
                    evidence.roles or evidence.topic or evidence.accept
                ) and not matches(
                    request.message, p.events[event_id].outcomes[action['outcome']].patterns
                ) and field not in project_change and not (
                    f.project.confirmed.roles if field == 'roles' else f.project.confirmed.topic
                ):
                    kind = 'NONE'
                    action = dict(type=kind, target=None, reason='project_agreement_pending')
                    target = None
        approved=False;reason=action['reason'];reply=proposal.reply if safe_korean(proposal.reply) and safe_dialogue(proposal.reply) else '조금 더 이야기해 볼까요?'
        places={l.location_id:l for l in bundle.locations};pending=next((x for x in s.pending_actions if x.action_type=='MOVE'),None)
        reachable=target in places and target in places[s.scene.location_id].neighbors and f.chapter in p.places[target].chapters and p.places[target].mode=='together'
        def mutual():return proposal.character_reaction=='ACCEPT'
        def meets(o):return all(f.facts.get(x,False) for x in o.require) and (not o.reaction_accept or mutual()) and (not o.statuses or rel.status in o.statuses)
        def refuse(why):
            nonlocal reason,reply
            reason=why;reply='지금은 그 조건이 맞지 않아요. 서로 이야기하면서 정해요.'
        # Specialized event actions obey the same canonical event location constraints.
        sites={'SHARE_FEELINGS':m[6],'RESOLVE_CONFLICT':m[10],'CONFESS':m[7],'AGREE_FUTURE':m[16],'PROPOSE':m[17]}
        if kind in sites and (f.remote or s.scene.location_id not in next(e.allowed_locations for e in bundle.events if e.event_id==sites[kind])):
            refuse('relationship_event_wrong_location');kind='NONE'
        if kind=='NONE':pass
        elif kind in {'INVITE','OFFER'}:
            if pending and kind=='INVITE' and reachable and mutual():
                from app.services.final_movement import agreement
                if pending.target_id==target and agreement(s,pending):
                    pending.status='ACCEPTED';f.promises[pending.action_id].status='ACCEPTED';f.promises[pending.action_id].accepted=True
                    approved=True;reply=places[target].name+'에 같이 가요.'
                else:
                    old=f.promises.get(pending.action_id)
                    expired=bool(old and old.target_id==pending.target_id and old.status in {'PROPOSED','ACCEPTED','EXPIRED'} and (old.deadline<f.day or old.status=='EXPIRED'))
                    replaced=bool(old and old.target_id==pending.target_id and old.status in {'PROPOSED','ACCEPTED','EXPIRED'} and pending.target_id!=target and action.get('replace_pending'))
                    if expired and pending.target_id==target or replaced:
                        old.status='EXPIRED' if expired else 'CANCELLED';s.pending_actions.remove(pending);pending=None
            if approved:pass
            elif not reachable or pending:refuse('invalid_destination_or_existing_pending')
            elif kind=='INVITE' and not mutual():
                f.refusals[request.request_id]='INVITE';refuse('character_not_accepting')
            else:
                status='ACCEPTED' if kind=='INVITE' else 'PROPOSED'
                s.pending_actions.append(PendingAction(action_id=request.request_id,action_type='MOVE',target_id=target,status=status))
                f.promises[request.request_id]=SharedPromise(target_id=target,status=status,accepted=status=='ACCEPTED',created_day=f.day,deadline=f.day+1)
                reply=places[target].name+('에 같이 가요.' if kind=='INVITE' else '에 같이 갈까요?');approved=True
        elif kind=='ACCEPT':
            from app.services.final_movement import agreement
            if proposal.character_reaction in {'DECLINE','UNDECIDED'}:refuse('character_not_accepting')
            elif pending and pending.status=='PROPOSED' and pending.target_id==target and reachable and agreement(s,pending):
                pending.status='ACCEPTED';f.promises[pending.action_id].status='ACCEPTED';f.promises[pending.action_id].accepted=True;approved=True;reply=places[target].name+'에 같이 가요.'
            else:refuse('no_matching_character_offer')
        elif kind=='DECLINE':
            if pending and pending.target_id==target:
                f.promises[pending.action_id].status='CANCELLED';s.pending_actions.remove(pending);approved=True;reply='알겠어요. 그 약속은 취소할게요.'
            else:refuse('no_matching_pending')
        elif kind=='MOVE':
            record=f.promises.get(pending.action_id) if pending else None
            from app.services.final_movement import delivered_offer
            if (action.get('accept_current_offer') and reachable and pending and pending.target_id==target
                and pending.status=='PROPOSED' and record and record.status=='PROPOSED' and record.target_id==target
                and not record.accepted and record.deadline>=f.day and mutual() and delivered_offer(s,pending)):
                pending.status='ACCEPTED';record.status='ACCEPTED';record.accepted=True
            if not (reachable and pending and pending.status=='ACCEPTED' and pending.target_id==target and record and record.status=='ACCEPTED' and record.accepted and record.deadline>=f.day):refuse('missing_valid_movement_agreement')
            elif proposal.character_reaction in {'DECLINE','UNDECIDED'}:refuse('character_not_accepting')
            else:
                s.scene.location_id=target;f.remote=False;record.status='FULFILLED';s.pending_actions.remove(pending)
                if m[4] in complete_ids(s) and target in {'loc_festival','loc_cafe','loc_park'}:f.facts['personal_meeting']=True
                approved=True;reply=places[target].name+'에 도착했어요.'
        elif kind=='CONTACT':
            if target in places[s.scene.location_id].neighbors and f.chapter in p.places[target].chapters and mutual():
                for x in s.pending_actions:f.promises[x.action_id].status='CANCELLED'
                s.pending_actions.clear();s.scene.location_id=target;f.remote=True;approved=True;reply='각자 집에서 연락해요.'
            else:refuse('remote_contact_not_agreed_or_available')
        elif kind=='DISCLOSE':
            f.known_profile[target]=action['value'];f.disclosure_sources[target]=request.request_id;approved=True;reply='직접 말해 줘서 고마워요.'
        elif kind=='SOCIAL':
            social=action['social_kind'];rule=p.social[social];proof=proposal.evidence_id;promise=f.promises.get(proof);fault=proof in f.faults
            verified={'none':True,'promise_fulfilled':bool(promise and promise.status=='FULFILLED'),'promise_expired':bool(promise and promise.status=='EXPIRED' and promise.accepted and promise.target_id=='loc_cafe'),'promise_denial':bool(promise and promise.accepted and promise.target_id=='loc_cafe'),'fault':fault and proof not in f.apologized,'refusal':proof in f.refusals,'repeated_fault':len(f.faults)>=3}[rule.evidence]
            positive=max(rule.reward.affection,rule.reward.trust)>0
            counter=str(f.chapter)+':'+social;word=hashlib.sha256(re.sub(r'[^가-힣A-Za-z0-9]','',request.message).encode()).hexdigest();textkey=str(f.chapter)+':'+word
            limited=positive and (f.turn_index-f.social_recent.get(social,-1000)<=p.reward_window or f.social_counts.get(counter,0)>=p.category_quota_per_chapter or textkey in f.social_texts)
            if not verified:refuse('missing_verified_social_record')
            elif social=='solve_problem_together' and s.story.active_event_id!=m[3]:refuse('no_current_project_problem')
            elif social=='ignore_concern' and not (f.facts.get('job_known') or s.story.active_event_id==m[3]):refuse('no_confirmed_concern')
            elif social=='support_career' and not f.facts.get('job_known'):refuse('career_topic_not_revealed')
            elif social=='meaningful_date' and not (promise and promise.target_id in {'loc_cafe','loc_park','loc_festival'} and m[4] in complete_ids(s)):refuse('no_confirmed_personal_date')
            elif positive and rule.evidence!='none' and proof and 'proof:'+proof in f.reward_groups:reason='shared_evidence_already_rewarded'
            elif limited:
                reason='positive_reward_limited'
                if social=='sincere_apology':
                    f.apologized.append(proof);approved=True;reply='사과한 마음은 알겠어요. 실제 행동으로도 지켜 주세요.'
            else:
                if social=='solve_problem_together':
                    # Work is recorded now; its event outcome pays the sole reward.
                    f.facts['project_solution']=True;f.facts['improved']=True
                else:clamp_reward(s,rule.reward)
                if positive:
                    f.social_recent[social]=f.turn_index;f.social_counts[counter]=f.social_counts.get(counter,0)+1;f.social_texts.append(textkey)
                    if f.facts.get('conflict') and social in {'keep_promise','support_career','respect_opinion'}:f.facts['improved']=True
                if positive and rule.evidence!='none' and proof:f.reward_groups.append('proof:'+proof)
                if social=='sincere_apology':f.apologized.append(proof)
                if min(rule.reward.affection,rule.reward.trust)<0:
                    f.faults[request.request_id]=social
                    if social in {'career_coercion','ignore_refusal','severe_breach_of_trust','break_promise','verified_lie'}:f.facts['conflict']=True;f.facts['improved']=False
                approved=True
        elif kind in {'EVENT','SUB_EVENT'}:
            eid=target;rule=p.events[eid];e=next(x for x in bundle.events if x.event_id==eid);outcome=action['outcome'];o=rule.outcomes[outcome]
            enabled=(f.chapter in rule.chapters and s.scene.location_id in e.allowed_locations and s.story.event_status[eid]!='COMPLETED' and all(x in complete_ids(s) for x in rule.required_events) and rel.trust>=rule.min_trust and (f.remote if rule.remote else not f.remote))
            if kind=='EVENT':enabled=enabled and s.story.active_event_id==eid
            if eid==m[4]:
                performance=f.progression.get(eid)
                enabled=enabled and bool(performance and performance.phase=='PERFORMING' and performance.player_sources and performance.character_sources)
            enabled=enabled and meets(o)
            if eid in m[14:]:enabled=enabled and rel.status=='DATING'
            # Relationship events never accept model-selected success in place of consent actions.
            if (eid==m[7] and outcome in {'accepted','declined'}) or eid in {m[16],m[17]} or outcome=='breakup':enabled=False
            if eid==m[10] and outcome=='friend_support' and rel.status=='DATING':enabled=False
            if eid==m[10] and outcome=='mutual_agreement' and f.faults:
                enabled=enabled and all(x in f.apologized for x in f.faults) and f.facts.get('improved',False)
            if eid==m[13] and outcome=='parted' and f.ever_dated:enabled=False
            if not enabled:refuse('event_conditions_not_met')
            elif finish_event(s,bundle,eid,outcome):
                approved=True;reply=o.canonical_reply or e.title+'에 관한 이야기는 여기까지 해요.'
                if eid==m[13] and outcome=='parted':finish_story(s,bundle,'NORMAL');reply='마지막 학기를 마쳤네요. 앞으로 각자의 길을 응원할게요.'
        elif kind=='SHARE_FEELINGS':
            if 3<=f.chapter<=5 and f.facts.get('personal_meeting') and rel.trust>=60 and mutual():
                if not f.facts.get('feelings_shared'):f.progress_epoch+=1
                f.facts['feelings_shared']=True;approved=True;reply='서로의 마음을 솔직하게 이야기해요.'
                if s.story.active_event_id==m[6] and meets(p.events[m[6]].outcomes[p.events[m[6]].positive]):
                    finish_event(s,bundle,m[6],p.events[m[6]].positive)
            else:refuse('feelings_not_mutually_shared')
        elif kind=='RESOLVE_CONFLICT':
            repaired=not f.faults or all(x in f.apologized for x in f.faults)
            if f.facts.get('conflict') and repaired and f.facts.get('improved') and mutual():
                f.facts['conflict']=False;f.progress_epoch+=1;approved=True;reply='서로 합의한 방법으로 다시 노력해요.'
                if s.story.active_event_id==m[10] and meets(p.events[m[10]].outcomes[p.events[m[10]].positive]):
                    finish_event(s,bundle,m[10],p.events[m[10]].positive)
            else:refuse('conflict_not_resolved_by_actions')
        elif kind=='CONFESS':
            eligible=(3<=f.chapter<=5 and rel.status=='FRIENDS' and min(rel.affection,rel.trust)>=p.dating_threshold and m[6] in complete_ids(s) and f.facts.get('personal_meeting') and f.facts.get('feelings_shared') and not f.facts.get('conflict') and meets(p.events[m[7]].outcomes['accepted']))
            changed=f.last_confession_epoch is None or f.progress_epoch>f.last_confession_epoch
            if not changed:refuse('confession_needs_meaningful_change')
            else:
                f.last_confession_epoch=f.progress_epoch
                accepted=eligible and mutual();outcome='accepted' if accepted else 'deferred' if proposal.character_reaction=='UNDECIDED' else 'declined'
                if accepted:
                    rel.status='DATING';f.ever_dated=True;f.dating_day=max(f.day,p.events[m[7]].day) if s.story.active_event_id==m[7] else f.day;reply='나도 좋아해. 우리 사귀자.'
                else:
                    refuse('confession_not_accepted_or_eligible')
                    if proposal.character_reaction in {'DECLINE','UNDECIDED'}:f.refusals[request.request_id]='CONFESS'
                f.relationship_attempts.append(dict(request_id=request.request_id,kind='CONFESS',result=outcome))
                opportunity=s.story.active_event_id==m[7]
                if opportunity:finish_event(s,bundle,m[7],outcome)
                elif accepted:f.last_event_id=m[7];f.last_outcome='accepted';f.last_scene_version=s.state_version
                approved=accepted or opportunity
        elif kind=='BREAKUP':
            if rel.status=='DATING' and f.ever_dated and m[6] in complete_ids(s):
                rel.status='BROKEN_UP';f.facts['future_agreed']=False
                if s.story.active_event_id in {m[10],m[13]}:finish_event(s,bundle,s.story.active_event_id,'breakup')
                finish_story(s,bundle,'BAD');approved=True;reply='함께한 시간을 기억할게. 우리 이제 헤어지자.'
            else:refuse('breakup_requires_actual_dating')
        elif kind=='AGREE_FUTURE':
            if f.chapter==6 and rel.status=='DATING' and {m[14],m[15]}<=complete_ids(s) and not f.facts.get('conflict') and mutual() and meets(p.events[m[16]].outcomes['future_agreed']):
                if not f.facts.get('future_agreed'):f.progress_epoch+=1
                f.facts['future_agreed']=True;f.future_records.append(dict(request_id=request.request_id,result='AGREED'))
                if s.story.active_event_id==m[16]:finish_event(s,bundle,m[16],'future_agreed')
                approved=True;reply='앞으로 함께할 미래를 서로 합의했어.'
            else:refuse('future_not_mutually_agreed')
        elif kind=='CANCEL_FUTURE':
            if f.facts.get('future_agreed') and rel.status=='DATING':
                f.facts['future_agreed']=False;f.future_records.append(dict(request_id=request.request_id,result='REVOKED'));approved=True;reply='알겠어. 미래에 관한 합의는 다시 생각하자.'
            else:refuse('no_future_agreement')
        elif kind=='PROPOSE':
            eligible=(f.chapter==6 and rel.status=='DATING' and min(rel.affection,rel.trust)>=p.engaged_threshold and set(m[14:17])<=complete_ids(s) and f.facts.get('future_agreed') and not f.facts.get('conflict') and meets(p.events[m[17]].outcomes['accepted']))
            changed=f.last_proposal_epoch is None or f.progress_epoch>f.last_proposal_epoch
            if not changed:refuse('proposal_needs_meaningful_change')
            else:
                f.last_proposal_epoch=f.progress_epoch
                accepted=eligible and mutual();f.relationship_attempts.append(dict(request_id=request.request_id,kind='PROPOSE',result='accepted' if accepted else 'deferred' if proposal.character_reaction=='UNDECIDED' else 'declined'))
                if accepted and s.story.active_event_id==m[17]:
                    rel.status='ENGAGED';finish_event(s,bundle,m[17],'accepted');finish_story(s,bundle,'HAPPY');approved=True;reply='응. 우리 결혼하자.'
                else:
                    if proposal.character_reaction in {'DECLINE','UNDECIDED'}:f.refusals[request.request_id]='PROPOSE'
                    refuse('proposal_not_accepted_or_eligible')
        else:refuse('unsupported_final_action')
        from app.services.final_memory import record_disclosures
        record_disclosures(s,request)
        from app.services.final_personal import apply_facts
        apply_facts(s,request,proposal.discussion)
        if kind=='MOVE' and approved:
            appointment=next((a for a in f.discussion.appointments if a.appointment_id==f.discussion.active_appointment_id),None)
            if appointment and appointment.status=='CONFIRMED' and appointment.day==f.day and appointment.location_id==s.scene.location_id:
                f.discussion.scene_phase='AT_MEETING'
        if kind in {'ACCEPT','DECLINE','MOVE'} and approved:
            for offer in f.discussion.offers:
                if offer.kind=='movement' and offer.location_id==target and offer.status=='PROPOSED':
                    offer.status='CANCELLED' if kind=='DECLINE' else 'ACCEPTED'
        if proposal.discussion and proposal.discussion.scene:
            from app.services.final_discussion import advance_to_meeting
            scene_reason=advance_to_meeting(s,bundle,proposal.discussion.scene,request.message)
        else:scene_reason=None
        promote(s,bundle);activate_next(s,bundle)
        from app.services.final_progression import sync
        sync(s,request,bundle,prior=state)
        if approved and kind=='EVENT' and target=='event_03_first_project':
            from app.schemas.final_state import SceneProgress
            record=f.progression.setdefault(target,SceneProgress(introduced_source=request.request_id))
            record.phase='COMPLETED'
            if request.request_id not in record.player_sources:
                record.player_sources=(record.player_sources+[request.request_id])[-16:]
                record.work_evidence=(record.work_evidence+[request.message[:300]])[-8:]
        if approved:
            if not s.story.ending_id:s.scene.emotion=proposal.emotion
            else:s.scene.emotion='sad' if s.story.ending_id=='BAD' else 'happy' if s.story.ending_id=='HAPPY' else 'neutral'
            s.scene.revision+=1
        detail=dict(request_id=request.request_id,raw_action=proposal.action.type,action=kind,target_id=target,approved=approved,reason=reason,chapter=f.chapter,day=f.day,project_confirmed=sorted(project_change))
        if proposal.discussion:
            detail['discussion_notes']=locals().get('discussion_notes',[])
            detail['scene_progress']=scene_reason
        if diagnostics is not None:diagnostics.update(detail)
        logger.debug('final director decision %s',detail)
        return FinalGameState.model_validate(s.model_dump()),reply


def finalize_character_offers(state,bundle,semantic,reply,request,*,repair=False,allow_commit=True,anchor_day=None,origin=None,proposal=None,history=()):
    """Trial finalization, called only for the reply actually selected for display."""
    from app.services.final_discussion import register_offers
    trial=state.model_copy(deep=True)
    changes=register_offers(trial,bundle,semantic,reply,request.request_id,repair=repair,allow_commit=allow_commit,anchor_day=anchor_day,player_text=request.message)
    if not repair and allow_commit:
        from app.services.final_discussion import commit_delivered_role
        changes|=commit_delivered_role(trial,reply,request.request_id,semantic,request.message)
    if not repair:
        for eid,field in [('event_02_team_agreement','roles'),('event_03_first_project','topic')]:
            if field not in changes or trial.story.active_event_id!=eid:continue
            event=next(e for e in bundle.events if e.event_id==eid)
            if trial.scene.location_id not in event.allowed_locations:continue
            rule=bundle.final_policy.events[eid]
            outcome=rule.outcomes[rule.positive]
            rel=trial.relationships[trial.scene.character_id]
            if not (trial.final_story.chapter in rule.chapters and all(e in complete_ids(trial) for e in [*rule.required_events,*event.prerequisites]) and rel.trust>=rule.min_trust and all(trial.final_story.facts.get(k,False) for k in outcome.require) and (not rule.remote or trial.final_story.remote) and (not outcome.statuses or rel.status in outcome.statuses) and (not outcome.reaction_accept or allow_commit)):
                continue
            if finish_event(trial,bundle,eid,rule.positive):
                promote(trial,bundle);activate_next(trial,bundle);trial.scene.revision+=1
    from app.services.final_progression import sync,selected_activity
    sync(trial,request,bundle,prior=origin)
    if not repair and origin is not None and proposal is not None:
        trial=selected_activity(trial,origin,bundle,request,proposal,reply,history)
    return FinalGameState.model_validate(trial.model_dump())
