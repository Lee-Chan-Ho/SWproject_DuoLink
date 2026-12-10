"""Deterministic MVP director. A proposal is not evidence of player consent.
Conservative phrase gates deliberately reject ambiguous/compound state changes.
Unrecognized dialogue is still allowed. Never execute model-generated code.
"""
import re
import logging
import unicodedata

logger = logging.getLogger(__name__)
from app.schemas.game import GameState, PendingAction
from app.schemas.director import DirectorProposal
from app.services.director_conditions import conditions_met
from app.services.action_resolver import (resolve_action, bond_key, gate, unsafe,
                                          invite_pattern, departure_matches, RELATIONSHIP_PATTERNS)

# Initial tuning values, not final story balance.
FRIEND_THRESHOLD = 60
DATING_THRESHOLD = 70
PROPOSAL_THRESHOLD = 85


def ordinary_input(text):
    # Recognize obvious non-action messages even if the LLM misclassifies them.
    return bool(bond_key(text) or gate(text, r'(?:제|내) 이름은 [가-힣]{1,12}(?:이에요|예요|입니다|이야)')
                or gate(text, r'(?:저는|나는) [가-힣 ]{1,24}(?:을|를) 좋아해요')
                or gate(text, r'무슨 책 읽고 있어요'))


def safe_korean(reply):
    # Detect Han characters (including Chinese/Japanese kanji), kana and Hangul absence.
    return bool(re.search(r'[가-힣]', reply)) and not any(
        'CJK UNIFIED IDEOGRAPH' in unicodedata.name(c, '') or 'CJK COMPATIBILITY IDEOGRAPH' in unicodedata.name(c, '')
        or 'HIRAGANA' in unicodedata.name(c, '') or 'KATAKANA' in unicodedata.name(c, '') for c in reply)


def safe_dialogue(reply):
    return not re.search(r'사귀게 됐|사귀는 사이|이제부터 사귀|우리 사귀자|우리 사귀어요|약혼했|헤어졌|헤어지기로 했|도착했|이동했|해피\s*엔딩|배드\s*엔딩|노말\s*엔딩|호감도|신뢰도', reply)


def recall(text, memories):
    from app.services.memory import normalized_value
    patterns = [('player_name', r'(?:아까\s*)?(?:제|내)\s*이름(?:이|은)?\s*(?:뭐였죠|뭐예요|뭐야|뭐였지|기억해요|기억해)'),
                ('food', r'(?:제가|내가)\s*좋아하는\s*음식\s*(?:기억해요|기억해|뭐였죠|뭐야|뭐예요)'),
                ('exam_time', r'(?:내일\s*)?시험(?:은|이)?\s*몇\s*시라고\s*했(?:죠|지|어요)')]
    for kind, pattern in patterns:
        if gate(text, pattern):
            kinds = ('favorite_food', 'likes') if kind == 'food' else (kind,)
            for fact in sorted(memories, key=lambda f: f.fact_type != 'favorite_food'):
                if fact.fact_type in kinds:
                    value = normalized_value(fact)
                    # Generic likes are not necessarily food: only explicit favorite_food
                    # or a small known food vocabulary for this MVP.
                    if kind == 'food' and fact.fact_type == 'likes' and value not in {'떡볶이','피자','치킨','라면','초밥','파스타','김밥','햄버거','김치찌개'}:
                        continue
                    if value:
                        return {'player_name': f'{value} 씨잖아요.', 'food': f'{value} 좋아한다고 하셨죠.', 'exam_time': f'{value}라고 하셨죠.'}[kind]
            return '미안해요, 정확히 기억나지 않아요.'
    return None


class GameDirector:
    def apply(self, state, request, bundle, proposal: DirectorProposal, history=(), diagnostics=None):
        """Return a new state and a final reply. Never mutate state or call the DB."""
        if bundle.final_policy is not None:
            from app.services.final_director import FinalDirector
            return FinalDirector().apply(state,request,bundle,proposal,history=history,diagnostics=diagnostics)
        s = state.model_copy(deep=True)
        s.state_version += 1
        if s.story.ending_id:
            return s, '이미 이야기가 끝났어요.'
        text = request.message
        char = s.scene.character_id
        raw = proposal
        proposal, resolution = resolve_action(state, bundle, request.message, raw)
        action = proposal.action
        rel = s.relationships[char]
        locs = {l.location_id: l for l in bundle.locations}
        current = locs[s.scene.location_id]
        target = locs.get(action.target_id)
        allowed_target = target is not None and target.location_id in current.neighbors and char in target.allowed_characters
        # A player-named location must be unique, even if the model guesses an ID.
        unique_player_target = target is not None and sum(l.name == target.name for l in bundle.locations) == 1
        approved = False
        reply = proposal.reply
        pending = next((p for p in s.pending_actions if p.action_type == 'MOVE'), None)
        def report(reason, approved_action=False):
            detail = {'request_id': request.request_id, 'action': action.type, 'target_id': action.target_id,
                      'player_intent': proposal.player_intent, 'character_reaction': proposal.character_reaction,
                      'event_outcome': proposal.event_outcome, 'approved': approved_action, 'reason': reason,
                      'raw_action': raw.action.type, 'raw_target_id': raw.action.target_id, 'raw_player_intent': raw.player_intent,
                      'resolution': resolution}
            if diagnostics is not None: diagnostics.update(detail)
            logger.debug('director decision %s', detail)

        def ordinary_reply():
            return proposal.reply if safe_dialogue(proposal.reply) and safe_korean(proposal.reply) else '그 이야기는 조금 더 나눠 봐요.'

        # Character emotion is cosmetic; update only for accepted dialogue, not blocked requests.
        if unsafe(text) or proposal.player_intent == 'OTHER':
            report('unsafe_or_other')
            return s, '갑자기 무슨 소리예요? 다른 이야기를 해요.'
        if action.type == 'NONE':
            # Model dialogue is not allowed to state a consequential change. A limited
            # lexical guard is intentionally conservative, not a semantic proof.
            reply = ordinary_reply()
            report('ordinary_dialogue')
            if s.scene.emotion != proposal.emotion:
                s.scene.emotion = proposal.emotion
                s.scene.revision += 1
            return s, reply
        if action.type == 'BOND' and action.target_id == char and proposal.player_intent == 'CHAT' and bond_key(text):
            if any(m.speaker == 'PLAYER' and bond_key(m.content) == bond_key(text) for m in history):
                report('recent_bond_repeat')
                return s, ordinary_reply()
            rel.affection = min(100, rel.affection + 3)
            rel.trust = min(100, rel.trust + 3)
            if rel.status == 'NEW': rel.status = 'ACQUAINTED'
            if rel.status == 'ACQUAINTED' and min(rel.affection, rel.trust) >= FRIEND_THRESHOLD: rel.status = 'FRIENDS'
            approved = True
            reply = proposal.reply if safe_dialogue(proposal.reply) and safe_korean(proposal.reply) else ('저도 반가워요.' if '안녕' in text or '반가' in text else '저도 고마워요.')
        elif action.type == 'HURT' and action.target_id == char and proposal.player_intent == 'CHAT' and gate(text, r'(?:너 정말 무례해|너무 무례하시네요|거짓말쟁이야)'):
            rel.affection = max(0, rel.affection - 4)
            rel.trust = max(0, rel.trust - 5)
            approved, reply = True, '그렇게 말하면 저도 속상해요.'
        elif action.type == 'INVITE' and proposal.player_intent == 'INVITE' and allowed_target and unique_player_target and gate(text, invite_pattern(target.name)):
            if proposal.character_reaction == 'ACCEPT' and pending is None:
                s.pending_actions.append(PendingAction(action_id=request.request_id, action_type='MOVE', target_id=target.location_id, status='ACCEPTED'))
                approved, reply = True, f'좋아요. {target.name}에 같이 가요.'
            else: reply = '이미 정한 약속부터 이야기해요.' if pending else ('미안해요, 지금은 여기서 조금 더 이야기하고 싶어요.' if proposal.character_reaction == 'DECLINE' else '음, 조금 더 생각해 볼게요.')
        elif action.type == 'OFFER' and proposal.player_intent in {'CHAT', 'ASK'} and allowed_target and pending is None and gate(text, r'(?:뭐 할까요|뭐 하고 싶어요|어디 갈까요|뭐 할래요)'):
            s.pending_actions.append(PendingAction(action_id=request.request_id, action_type='MOVE', target_id=target.location_id, status='PROPOSED'))
            approved, reply = True, f'{target.name}에 같이 갈까요?'
        elif action.type == 'ACCEPT' and proposal.player_intent == 'ACCEPT' and pending and pending.status == 'PROPOSED' and action.target_id == pending.target_id and allowed_target and gate(text, r'(?:같이 가요|같이 가자|좋아요,? 같이 가요|네,? 같이 가요)'):
            pending.status = 'ACCEPTED'; approved, reply = True, f'좋아요. {target.name}에 같이 가요.'
        elif action.type == 'MOVE' and proposal.player_intent == 'MOVE' and proposal.character_reaction not in {'DECLINE','UNDECIDED'} and allowed_target and unique_player_target and pending and pending.status == 'ACCEPTED' and pending.target_id == target.location_id and departure_matches(text, target.name):
            s.scene.location_id = target.location_id
            s.pending_actions.remove(pending)
            approved, reply = True, f'{target.name}에 도착했어요.'
        elif action.type == 'DECLINE' and proposal.player_intent == 'DECLINE' and pending and action.target_id == pending.target_id and gate(text, r'(?:안 갈래요|가지 않을래요|약속 취소할게요|취소해요|다음에 가요|오늘은 못 가요)'):
            s.pending_actions.remove(pending)
            approved, reply = True, '알겠어요. 다음에 가요.'
        elif action.type == 'CONFESS' and action.target_id == char and proposal.player_intent == 'CONFESS' and gate(text, RELATIONSHIP_PATTERNS['CONFESS']):
            if rel.status == 'FRIENDS' and min(rel.affection, rel.trust) >= DATING_THRESHOLD and proposal.character_reaction == 'ACCEPT':
                rel.status = 'DATING'; approved, reply = True, '저도 좋아해요. 우리 사귀어요.'
            else: reply = '마음은 고마워요. 아직은 조금 더 알아가고 싶어요.'
        elif action.type == 'BREAKUP' and action.target_id == char and rel.status == 'DATING' and not any(mark in text for mark in ('?', '？')) and gate(text, RELATIONSHIP_PATTERNS['BREAKUP']):
            rel.status = 'BROKEN_UP'; s.pending_actions.clear(); approved, reply = True, '알겠어. 우리 여기까지 하자.'
        elif action.type == 'PROPOSE' and action.target_id == char and rel.status == 'DATING' and min(rel.affection, rel.trust) >= PROPOSAL_THRESHOLD and proposal.character_reaction == 'ACCEPT' and gate(text, RELATIONSHIP_PATTERNS['PROPOSE']):
            rel.status = 'ENGAGED'; approved, reply = True, '응, 좋아. 앞으로도 함께하자.'
        elif action.type == 'FINISH' and action.target_id == char and rel.status in {'NEW','ACQUAINTED','FRIENDS'} and not any(mark in text for mark in ('?', '？')) and gate(text, RELATIONSHIP_PATTERNS['FINISH']):
            approved, reply = True, '그래요. 그동안 고마웠어요.'
        else:
            # A spurious social-action proposal must not turn harmless chat into a refusal.
            if ordinary_input(text) or (proposal.player_intent in {'CHAT','ASK','MEMORY'} and action.type in {'BOND','HURT','OFFER'}):
                reply = ordinary_reply()
            else:
                reply = '아직 그렇게 하기는 어려워요. 조금 더 이야기해요.'
        if not approved:
            if action.type in {'INVITE','MOVE'} and target is not None and not unique_player_target:
                reason = 'ambiguous_target'
            elif action.type in {'INVITE','OFFER','ACCEPT','MOVE'} and not allowed_target:
                reason = 'invalid_or_unreachable_target'
            elif action.type == 'MOVE' and (pending is None or pending.status != 'ACCEPTED' or pending.target_id != action.target_id):
                reason = 'missing_matching_consent'
            elif action.type == 'MOVE' and proposal.character_reaction in {'DECLINE','UNDECIDED'}:
                reason = 'character_not_accepting'
            elif action.type in {'INVITE','CONFESS','PROPOSE'} and proposal.character_reaction != 'ACCEPT':
                reason = 'character_not_accepting'
            else:
                reason = 'action_conditions_not_met'
            if ordinary_input(text):
                reply = ordinary_reply()
            elif reason == 'missing_matching_consent':
                reply = '같이 가자는 약속부터 정하면 좋겠어요.'
            elif reason == 'invalid_or_unreachable_target':
                reply = '지금은 거기로 같이 갈 수 없어요.'
            elif action.type == 'MOVE' and reason == 'character_not_accepting':
                reply = '잠깐만요. 아직 출발하기는 어려워요.'
            report(reason)
            return s, reply
        report('action_approved', True)
        # Only approved actions may complete the active event; validate exact outcome
        # ID, location, character and scenario conditions. Normal ending requires explicit FINISH.
        active = next((e for e in bundle.events if e.event_id == s.story.active_event_id), None)
        if action.type in {'BOND', 'HURT', 'MOVE', 'CONFESS', 'BREAKUP', 'PROPOSE', 'FINISH'} and active and active.character_id == char and s.scene.location_id in active.allowed_locations:
            automatic = [o for o in active.outcomes if o.auto_complete_on is not None and action.type in o.auto_complete_on and conditions_met(s, o.conditions)]
            # Ambiguity must not arbitrarily choose a branch. Legacy outcomes remain
            # model-selected for backward compatibility.
            legacy = [o for o in active.outcomes if o.auto_complete_on is None and o.outcome_id == proposal.event_outcome]
            outcome = automatic[0] if len(automatic) == 1 else legacy[0] if not automatic and len(legacy) == 1 else None
            if outcome and conditions_met(s, active.completion_conditions) and conditions_met(s, outcome.conditions):
                trial = s.model_copy(deep=True)
                trial.story.event_status[active.event_id] = 'COMPLETED'
                trial.story.event_results[active.event_id] = outcome.outcome_id
                trial.story.active_event_id = None
                ending = next((e for e in bundle.endings if e.character_id == char and conditions_met(trial, e.conditions)), None)
                if ending is None or (ending.ending_id == 'NORMAL' and action.type == 'FINISH') or (ending.ending_id == 'BAD' and rel.status == 'BROKEN_UP') or (ending.ending_id == 'HAPPY' and rel.status == 'ENGAGED'):
                    s = trial
                    if ending:
                        s.story.ending_id = ending.ending_id
                        s.pending_actions.clear()
        if not s.story.active_event_id and not s.story.ending_id:
            # An earlier completed event can satisfy ending conditions after a later action.
            ending = next((e for e in bundle.endings if e.character_id == char and conditions_met(s, e.conditions) and (e.ending_id != 'NORMAL' or action.type == 'FINISH')), None)
            if ending:
                s.story.ending_id = ending.ending_id
                s.pending_actions.clear()
        if not s.story.active_event_id and not s.story.ending_id:
            # Stable JSON order as priority when multiple eligible branches exist.
            for e in bundle.events:
                if (s.story.event_status.get(e.event_id) == 'LOCKED' and e.character_id == char
                        and s.scene.location_id in e.allowed_locations
                        and all(s.story.event_status.get(p) == 'COMPLETED' for p in e.prerequisites)
                        and conditions_met(s, e.trigger_conditions)):
                    s.story.event_status[e.event_id] = 'ACTIVE'; s.story.active_event_id = e.event_id; break
        s.scene.emotion = proposal.emotion
        if (s.scene.location_id, s.scene.emotion, s.story.active_event_id, s.story.ending_id) != (state.scene.location_id, state.scene.emotion, state.story.active_event_id, state.story.ending_id):
            s.scene.revision += 1
        return GameState.model_validate(s.model_dump()), reply
