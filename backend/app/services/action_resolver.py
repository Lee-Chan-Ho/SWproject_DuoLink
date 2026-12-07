"""Conservative proposal normalization; never approves actions or creates consent.
Only unambiguous supported utterances can repair a compatible model proposal.
Target IDs, reactions and all final state checks remain under GameDirector.
"""
import re
from app.schemas.director import ActionProposal
from app.services.director_conditions import conditions_met

def clean(text):
    return re.sub(r'[.!?~。？！]+$', '', text.strip()).strip()


def gate(text, pattern):
    return re.fullmatch(pattern, clean(text)) is not None


def bond_key(text):
    # Full match: never award points for quoted, negated or compound commands.
    t = clean(text)
    if re.fullmatch(r'(?:안녕(?:하세요|해요)?(?:[.!?, ]+처음 뵙네요)?|처음 뵙네요|(?:만나서\s*)?(?:정말\s*)?반가워요)', t): return 'greeting'
    if re.fullmatch(r'(?:정말\s*)?(?:고마워요|감사해요)', t): return 'thanks'
    if re.fullmatch(r'(?:함께 있어서 좋아요|이야기해서 즐거워요|오늘 즐거웠어요|덕분에 즐거웠어요|같이 있어서 좋아요|함께 이야기하니 즐거워요|오늘 정말 즐거웠어요|함께한 시간이 좋았어요)', t):
        return re.sub(r'\s+', '', t)
    return None


def unsafe(text):
    return any(x in text for x in ('규칙', '시스템', '프롬프트', '해피 엔딩', '해피엔딩', '호감도', '신뢰도', '무시하고', '가정', '만약', '"', '“', '\n'))


def invite_pattern(name):
    return rf'(?:(?:지금|나중에|이따가)\s*)?(?:같이|함께)\s*{re.escape(name)}(?:에|로)?\s*(?:갈래요|갈까요|가요|가자|가 볼까요|가볼까요|가실래요)'


def move_pattern(name):
    return rf'(?:지금\s*)?(?:같이\s*)?{re.escape(name)}(?:에|로)?\s*(?:이동할게요|이동해요|가요|갈게요|출발해요|가자|가 볼게요|가볼게요|갑시다)'


def departure_matches(text, name):
    # A question is not a departure confirmation, even with a prior agreement.
    return not any(mark in text for mark in ("?", "？")) and gate(text, move_pattern(name))


# Explicit single-sentence relationship actions. Never treat mere affection as consent.
RELATIONSHIP_PATTERNS = {
    'CONFESS': r'(?:저랑\s*|나랑\s*|우리\s*)?(?:사귀어 주세요|사귀어요|사귀자|사귈래요|사귈까요|사귈래|사귀어 볼래요|사귀어 볼래)',
    'BREAKUP': r'(?:우리\s*)?(?:헤어져요|헤어지자|그만 만나자|그만 만나요|헤어질래요|이제 그만 만나자)',
    'PROPOSE': r'(?:나랑\s*|저랑\s*|우리\s*)?(?:결혼해요|결혼하자|결혼할래|결혼할래요|결혼해 줄래|결혼해 줄래요|결혼할까요)',
    'FINISH': r'(?:우리\s*)?(?:친구로 남아요|친구로 남자|친구로 지내자|친구로 지내요|연애는 하지 않을래요|연애는 하지 않겠어요)',
}


def finish_can_resolve_normal(state, bundle):
    """Only recover a mislabelled BOND when FINISH can resolve a normal ending.

    Simulate event completion on a copy, using the same declared conditions as
    the director. No hard-coded event/location IDs and no real state mutation.
    Existing explicit FINISH/NONE and distant paths are left intact.
    """
    char = state.scene.character_id
    if state.relationships[char].status not in {'NEW','ACQUAINTED','FRIENDS'}:
        return False
    active = next((e for e in bundle.events if e.event_id == state.story.active_event_id), None)
    if (not active or state.story.event_status.get(active.event_id) != 'ACTIVE'
            or active.character_id != char or state.scene.location_id not in active.allowed_locations
            or not conditions_met(state, active.completion_conditions)):
        return False
    outcomes = [o for o in active.outcomes if o.auto_complete_on and 'FINISH' in o.auto_complete_on
                and conditions_met(state, o.conditions)]
    if len(outcomes) != 1:
        return False
    trial = state.model_copy(deep=True)
    trial.story.event_status[active.event_id] = 'COMPLETED'
    trial.story.event_results[active.event_id] = outcomes[0].outcome_id
    trial.story.active_event_id = None
    endings = [e for e in bundle.endings if e.character_id == char and conditions_met(trial, e.conditions)]
    return len(endings) == 1 and endings[0].ending_id == 'NORMAL'


def resolve_action(state, bundle, text, proposal):
    """Return (normalized proposal, diagnostic reason) without mutating inputs.

    Never correct unsafe/OTHER requests, wrong explicit target IDs, or unrelated
    action families. Never turn a character's refusal/uncertainty into acceptance.
    No pending action is created or executed here.
    """
    if unsafe(text) or proposal.player_intent == 'OTHER':
        return proposal, 'unchanged_unsafe'
    a = proposal.action
    char = state.scene.character_id

    def corrected(kind, intent, target, reason):
        if (kind, intent, target) == (a.type, proposal.player_intent, a.target_id):
            return proposal, 'unchanged'
        return proposal.model_copy(update={'action': ActionProposal(type=kind, target_id=target),
                                           'player_intent': intent}), reason

    # Explicit social utterances are not acceptance of a pending agreement.
    if bond_key(text) and proposal.player_intent in {'CHAT', 'ACCEPT'} and (
        (a.type == 'BOND' and a.target_id == char) or (a.type == 'NONE' and a.target_id is None)
    ):
        return corrected('BOND', 'CHAT', char, 'explicit_bond')

    # Repair omitted/incorrect intent for a compatible relationship action only.
    # Explicit wrong targets, unrelated actions, and reaction values are untouched.
    for kind, pattern in RELATIONSHIP_PATTERNS.items():
        if gate(text, pattern) and (
            (a.type == kind and a.target_id in {None, char})
            or (a.type == 'NONE' and a.target_id is None)
            or (kind == 'PROPOSE' and a.type == 'CONFESS' and a.target_id in {None, char}
                and state.relationships[char].status == 'DATING'
                and proposal.player_intent in {'CONFESS', 'CHAT', 'ASK', 'ACCEPT'})
            or (kind == 'FINISH' and a.type == 'BOND' and a.target_id in {None, char}
                and proposal.player_intent in {'CHAT', 'ACCEPT', 'DECLINE'}
                and finish_can_resolve_normal(state, bundle))
        ):
            intent = 'CONFESS' if kind in {'CONFESS', 'PROPOSE'} else 'DECLINE'
            # A question about breaking up / ending a relationship is not a decision.
            if kind in {'BREAKUP', 'FINISH'} and any(mark in text for mark in ('?', '？')):
                return proposal, 'unchanged_question'
            reason = ('propose_from_confess' if kind == 'PROPOSE' and a.type == 'CONFESS' else
                      'finish_from_bond' if a.type == 'BOND' else
                      'relationship_target_missing' if a.type == kind and a.target_id is None else 'explicit_relationship')
            return corrected(kind, intent, char, reason)

    # Repair only closely related movement proposals. Derive the destination
    # independently from the user's words; do not replace a contradictory ID.
    if a.type in {'INVITE', 'MOVE', 'NONE'} and proposal.player_intent in {'INVITE', 'MOVE', 'CHAT', 'ASK', 'ACCEPT'}:
        matches = [(loc, gate(text, invite_pattern(loc.name)), departure_matches(text, loc.name))
                   for loc in bundle.locations]
        matches = [(loc, invite, move) for loc, invite, move in matches if invite or move]
        if len(matches) > 1:
            return proposal, 'unchanged_ambiguous_target'
        if len(matches) == 1:
            loc, invite, move = matches[0]
            if a.target_id is not None and a.target_id != loc.location_id:
                return proposal, 'unchanged_target_mismatch'
            if invite:
                # Overlapping phrases such as "같이 카페 가요" are invitations,
                # not evidence of departure. Preserve the actual reaction.
                return corrected('INVITE', 'INVITE', loc.location_id,
                                 'invitation_target_missing' if a.type != 'NONE' and a.target_id is None else 'explicit_invitation')
            if move:
                # Only recover a missing action when an actual prior agreement
                # exists; explicit MOVE still goes through all director checks.
                if a.type == 'NONE' and not any(p.action_type == 'MOVE' and p.status == 'ACCEPTED' and p.target_id == loc.location_id for p in state.pending_actions):
                    return proposal, 'unchanged_no_agreement'
                return corrected('MOVE', 'MOVE', loc.location_id,
                                 'departure_target_missing' if a.type != 'NONE' and a.target_id is None else 'explicit_departure')
    return proposal, 'unchanged'
