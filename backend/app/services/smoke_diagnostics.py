"""Additive smoke-report diagnostics; no influence on gameplay or pass criteria."""
from app.services.game_director import DATING_THRESHOLD, PROPOSAL_THRESHOLD


def decision_detail(trace):
    return next((t['detail'] for t in reversed(trace)
                 if isinstance(t['detail'], dict) and 'approved' in t['detail']), {})


def quality_detail(trace):
    detail = next((t['detail'] for t in reversed(trace)
                   if isinstance(t['detail'], dict) and 'quality_issues' in t['detail']), None)
    if detail is None:
        return {'checked': False, 'repair': 'not_applicable'}
    return {'checked': True, **{k: detail[k] for k in ('quality_issues','repair','final_quality_issues')},
            'repair_performed':detail.get('repair_performed', detail['repair'] != 'not_needed')}


def blocked_action(trace, expected, state):
    """Classify why an intended milestone did not occur; retain original trace."""
    d = decision_detail(trace)
    if not d:
        return 'missing_decision'
    if d.get('resolution') == 'unchanged_ambiguous_target' or d.get('reason') == 'ambiguous_target': return 'target_ambiguous'
    if d.get('resolution') == 'unchanged_target_mismatch': return 'target_mismatch'
    if d.get('action') != expected:
        return 'action_classification'
    reason = d.get('reason')
    if reason == 'invalid_or_unreachable_target':
        if d.get('target_id') is None: return 'target_missing'
        return 'target_unreachable'
    if expected in {'CONFESS','BREAKUP','PROPOSE','FINISH'}:
        if d.get('target_id') is None: return 'target_missing'
        if d.get('target_id') != state['scene']['character_id']: return 'target_mismatch'
    if reason == 'missing_matching_consent': return 'missing_matching_consent'
    if reason == 'character_not_accepting':
        return {'DECLINE':'character_declined','UNDECIDED':'character_undecided','NONE':'character_no_acceptance'}.get(d.get('character_reaction'),'character_not_accepting')
    if expected in {'CONFESS','PROPOSE'}:
        rel = state['relationships'][state['scene']['character_id']]
        if rel['status'] != ('FRIENDS' if expected == 'CONFESS' else 'DATING') and not d.get('approved'):
            return 'relationship_status_unmet'
        if min(rel['affection'],rel['trust']) < (DATING_THRESHOLD if expected == 'CONFESS' else PROPOSAL_THRESHOLD):
            return 'relationship_score_unmet'
    if d.get('approved'): return 'event_or_ending_conditions_unmet'
    return reason or 'unknown_blocker'


def quality_summary(rows):
    checked = [r['dialogue_quality'] for r in rows if r.get('dialogue_quality', {}).get('checked')]
    return {'checked_generated_turns': len(checked),
            'repair_requested': sum(q['repair'] != 'not_needed' for q in checked),
            'repair_accepted': sum(q['repair'] == 'accepted' for q in checked),
            'remaining_flagged_turns': sum(bool(q['final_quality_issues']) for q in checked),
            'remaining_speaker_issue_turns': sum(any(i in {'self_as_partner','malformed_self_intro'} for i in q['final_quality_issues']) for q in checked)}


def timing_summary(rows):
    """Request wall time, including any repair; no API response fields added."""
    timed = [r for r in rows if isinstance(r.get('seconds'), (int,float))]
    def mean(group):
        return round(sum(r['seconds'] for r in group)/len(group), 3) if group else None
    def direct(row):
        return row.get('case', '').startswith('recall_') or any(
            isinstance(t.get('detail'),dict) and t['detail'].get('memory_direct_lookup')
            for t in row.get('director_trace', []))
    def performed(row):
        q = row.get('dialogue_quality', {})
        return q.get('repair_performed', q.get('checked') and q.get('repair') != 'not_needed')
    repaired = [r for r in timed if performed(r)]
    return {'timed_turns':len(timed), 'first_turn_seconds':timed[0]['seconds'] if timed else None,
            'average_seconds':mean(timed), 'without_direct_recall_average_seconds':mean([r for r in timed if not direct(r)]),
            'direct_recall_turns':sum(bool(direct(r)) for r in timed),
            'repair_requested':sum(r.get('dialogue_quality',{}).get('checked',False) and r['dialogue_quality']['repair'] != 'not_needed' for r in timed),
            'repair_performed':len(repaired),
            'repair_accepted':sum(r.get('dialogue_quality',{}).get('repair') == 'accepted' for r in timed),
            'with_repair_average_seconds':mean(repaired),
            'without_repair_average_seconds':mean([r for r in timed if not performed(r)])}
