"""Declarative scenario format v1. Conditions are data, never executable code."""
from typing import Annotated, Literal
from pydantic import Field, StringConstraints, model_validator, model_serializer
from app.schemas.game import StrictModel

Id = Annotated[str, StringConstraints(pattern=r'^[a-z][a-z0-9_]{0,63}$')]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
RelationshipStatus = Literal['NEW', 'ACQUAINTED', 'FRIENDS', 'DATING', 'BROKEN_UP', 'ENGAGED']
EndingId = Literal['NORMAL', 'BAD', 'HAPPY']


class WorldConfig(StrictModel):
    schema_version: Literal[1]
    scenario_id: Id
    scenario_version: int = Field(ge=1)
    title: Text
    description: Text
    rules: list[Text] = Field(min_length=1)
    initial_location_id: Id
    initial_character_id: Id
    initial_event_id: Id


class CharacterConfig(StrictModel):
    character_id: Id
    name: Text
    age: int = Field(ge=18, le=120)
    occupation: Text
    appearance: Text
    background: Text
    personality: list[Text] = Field(min_length=1)
    likes: list[Text]
    dislikes: list[Text]
    boundaries: list[Text]
    speech_style: dict[RelationshipStatus, Text]
    dialogue_examples: dict[RelationshipStatus, list[Text]]
    image_id: Id
    voice_id: Id
    initial_affection: int = Field(ge=0, le=100)
    initial_trust: int = Field(ge=0, le=100)

    @model_validator(mode='after')
    def speech_coverage(self):
        stages = {'NEW', 'ACQUAINTED', 'FRIENDS', 'DATING', 'BROKEN_UP', 'ENGAGED'}
        if set(self.speech_style) != stages or set(self.dialogue_examples) != stages:
            raise ValueError('speech style and examples must cover all relationship stages')
        if any(not examples for examples in self.dialogue_examples.values()):
            raise ValueError('each relationship stage needs a dialogue example')
        return self


class LocationConfig(StrictModel):
    location_id: Id
    name: Text
    description: Text
    background_id: Id
    neighbors: list[Id]
    allowed_characters: list[Id] = Field(min_length=1)


class RelationshipCondition(StrictModel):
    character_id: Id
    min_affection: int = Field(default=0, ge=0, le=100)
    max_affection: int = Field(default=100, ge=0, le=100)
    min_trust: int = Field(default=0, ge=0, le=100)
    max_trust: int = Field(default=100, ge=0, le=100)
    statuses: list[RelationshipStatus] = Field(default_factory=list)

    @model_validator(mode='after')
    def bounds(self):
        if self.min_affection > self.max_affection or self.min_trust > self.max_trust:
            raise ValueError('invalid relationship range')
        if len(self.statuses) != len(set(self.statuses)):
            raise ValueError('duplicate relationship status')
        return self


class OutcomeCondition(StrictModel):
    event_id: Id
    outcome_id: Id


class Conditions(StrictModel):
    """All listed conditions are AND; statuses within one relationship are OR."""
    completed_events: list[Id] = Field(default_factory=list)
    event_outcomes: list[OutcomeCondition] = Field(default_factory=list)
    relationships: list[RelationshipCondition] = Field(default_factory=list)


class EventOutcome(StrictModel):
    outcome_id: Id
    description: Text
    conditions: Conditions = Field(default_factory=Conditions)
    # None preserves legacy model-selected outcomes. Explicit list is deterministic.
    auto_complete_on: list[Literal['BOND', 'HURT', 'MOVE', 'CONFESS', 'BREAKUP', 'PROPOSE', 'FINISH']] | None = Field(default=None, min_length=1)


class EventConfig(StrictModel):
    event_id: Id
    title: Text
    description: Text
    allowed_locations: list[Id] = Field(min_length=1)
    character_id: Id
    prerequisites: list[Id] = Field(default_factory=list)
    trigger_conditions: Conditions = Field(default_factory=Conditions)
    completion_conditions: Conditions = Field(default_factory=Conditions)
    outcomes: list[EventOutcome] = Field(min_length=1)
    # Repeatable ambient events are a future director feature, not supported by state v1.
    repeatable: Literal[False] = False


class EndingConfig(StrictModel):
    ending_id: EndingId
    title: Text
    description: Text
    character_id: Id
    conditions: Conditions


from app.schemas.final_policy import FinalPolicy


class ScenarioBundle(StrictModel):
    final_policy: FinalPolicy | None = None
    world: WorldConfig
    characters: list[CharacterConfig] = Field(min_length=1)
    locations: list[LocationConfig] = Field(min_length=1)
    events: list[EventConfig] = Field(min_length=1)
    endings: list[EndingConfig] = Field(min_length=3, max_length=3)

    @model_validator(mode='after')
    def references(self):
        def index(items, attr):
            result = {getattr(item, attr): item for item in items}
            if len(result) != len(items):
                raise ValueError(f'duplicate {attr}')
            return result

        def subset(ids, known, label):
            if len(ids) != len(set(ids)) or not set(ids) <= set(known):
                raise ValueError(f'invalid/duplicate reference: {label}')

        chars = index(self.characters, 'character_id')
        locs = index(self.locations, 'location_id')
        events = index(self.events, 'event_id')
        endings = index(self.endings, 'ending_id')
        outcomes = {key: index(event.outcomes, 'outcome_id') for key, event in events.items()}
        w = self.world
        subset([w.initial_character_id], chars, 'initial character')
        subset([w.initial_location_id], locs, 'initial location')
        subset([w.initial_event_id], events, 'initial event')
        for loc in locs.values():
            subset(loc.neighbors, locs, f'{loc.location_id} neighbors')
            subset(loc.allowed_characters, chars, f'{loc.location_id} characters')
            if loc.location_id in loc.neighbors:
                raise ValueError('location cannot link to itself')
        reachable = {w.initial_location_id}
        while True:
            expanded = reachable | {n for k in reachable for n in locs[k].neighbors}
            if expanded == reachable:
                break
            reachable = expanded
        if reachable != set(locs):
            raise ValueError('unreachable location from initial location')

        def conditions(c, label):
            subset(c.completed_events, events, label)
            subset([r.character_id for r in c.relationships], chars, label)
            subset([o.event_id for o in c.event_outcomes], events, label)
            for o in c.event_outcomes:
                subset([o.outcome_id], outcomes[o.event_id], label)
            return set(c.completed_events) | {o.event_id for o in c.event_outcomes}

        deps = {}
        for e in events.values():
            subset(e.allowed_locations, locs, e.event_id)
            subset([e.character_id], chars, e.event_id)
            if any(e.character_id not in locs[l].allowed_characters for l in e.allowed_locations):
                raise ValueError(f'event character not allowed at location: {e.event_id}')
            subset(e.prerequisites, events, e.event_id)
            deps[e.event_id] = set(e.prerequisites) | conditions(e.trigger_conditions, e.event_id)
            deps[e.event_id] |= conditions(e.completion_conditions, e.event_id)
            # Outcome-specific dependencies are checked for valid references; branch conditions
            # can refer to earlier events, but cannot depend on this event itself.
            for o in e.outcomes:
                if e.event_id in conditions(o.conditions, e.event_id):
                    raise ValueError('outcome cannot depend on its own event')
        done = set()
        while len(done) < len(events):
            ready = {k for k, v in deps.items() if k not in done and v <= done}
            if not ready:
                raise ValueError('cyclic event dependencies')
            done |= ready
        first = events[w.initial_event_id]
        if (deps[first.event_id] or first.trigger_conditions.relationships or
                first.character_id != w.initial_character_id or
                w.initial_location_id not in first.allowed_locations):
            raise ValueError('initial event must be immediately available in initial scene')
        if set(endings) != {'NORMAL', 'BAD', 'HAPPY'}:
            raise ValueError('all three ending types required')
        required_statuses = {'NORMAL': {'NEW', 'ACQUAINTED', 'FRIENDS'},
                             'BAD': {'BROKEN_UP'}, 'HAPPY': {'ENGAGED'}}
        for e in endings.values():
            subset([e.character_id], chars, e.ending_id)
            if not conditions(e.conditions, e.ending_id):
                raise ValueError('ending must require story progress')
            target = next((r for r in e.conditions.relationships if r.character_id == e.character_id), None)
            if not target or not target.statuses or not set(target.statuses) <= required_statuses[e.ending_id]:
                raise ValueError(f'ending relationship constraint invalid: {e.ending_id}')
        return self

    @model_serializer(mode='wrap')
    def serialize_compatible(self,handler):
        data=handler(self)
        if self.final_policy is None:data.pop('final_policy',None)
        return data
