"""Shared, read-only scenario condition evaluation."""
def conditions_met(state, c):
    return (all(state.story.event_status.get(e) == 'COMPLETED' for e in c.completed_events)
            and all(state.story.event_status.get(o.event_id) == 'COMPLETED' and
                    state.story.event_results.get(o.event_id) == o.outcome_id for o in c.event_outcomes)
            and all((r := state.relationships.get(x.character_id)) is not None and
                    x.min_affection <= r.affection <= x.max_affection and
                    x.min_trust <= r.trust <= x.max_trust and
                    (not x.statuses or r.status in x.statuses) for x in c.relationships))

