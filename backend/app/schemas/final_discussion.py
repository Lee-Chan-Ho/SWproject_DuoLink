"""Untrusted semantic suggestions and session-local, validated discussion records."""
from typing import Literal
from pydantic import Field
from app.schemas.game import StrictModel

Actor = Literal['player', 'character', 'shared']
Task = Literal['research', 'presentation', 'design', 'writing']
Kind = Literal['roles', 'topic', 'meeting', 'movement']


class RoleTerm(StrictModel):
    actor: Actor
    task: Task
    mode: Literal['DECLARE', 'PROPOSE', 'CORRECT', 'CANCEL'] = 'PROPOSE'
    evidence: str = Field(min_length=2, max_length=300)


class TopicTerm(StrictModel):
    value: str | None = Field(default=None, min_length=2, max_length=64,
        description='최신 PLAYER 발화에서 주제를 나타내는 2~64자 원문 구절을 정확히 복사한다. 새 요약 제목을 창작하지 않는다. 이전 주제 수락은 reference를 쓰고 이미 확정됐으면 생략한다.')
    mode: Literal['PROPOSE', 'SET', 'CORRECT', 'CANCEL'] = 'PROPOSE'
    evidence: str = Field(min_length=2, max_length=300)


class MeetingTerm(StrictModel):
    appointment_id: str | None = Field(default=None, max_length=80)
    mode: Literal['PROPOSE', 'AMEND', 'CANCEL', 'COMPLETE'] = 'PROPOSE'
    relative_day: int | None = Field(default=None, ge=0, le=365)
    minute: int | None = Field(default=None, ge=0, le=1439)
    time_band: Literal['morning', 'afternoon', 'evening', 'night'] | None = None
    location_id: str | None = Field(default=None, max_length=64)
    purpose: Literal['project', 'study', 'casual', 'career', 'future'] | None = None
    evidence: str = Field(min_length=2, max_length=300)


class OfferReference(StrictModel):
    offer_id: str | None = Field(default=None, max_length=100)
    kind: Kind | None = None
    intent: Literal['ACCEPT', 'DECLINE', 'CANCEL']
    evidence: str = Field(min_length=2, max_length=300)


class MovementMeaning(StrictModel):
    intent: Literal['INVITE', 'OFFER', 'ACCEPT', 'DEPART', 'DECLINE', 'CANCEL']
    location_id: str = Field(min_length=1, max_length=64)
    evidence: str = Field(min_length=2, max_length=300)


class SceneMeaning(StrictModel):
    intent: Literal['NEXT_MEETING', 'ATTEND_MEETING', 'CONTINUE']
    evidence: str = Field(min_length=2, max_length=300)


class CharacterOffer(StrictModel):
    kind: Kind
    roles: list[RoleTerm] = Field(default_factory=list, max_length=3)
    topic: str | None = Field(default=None, min_length=2, max_length=64)
    meeting: MeetingTerm | None = None
    location_id: str | None = Field(default=None, max_length=64)
    commit: bool = False
    evidence: str = Field(min_length=2, max_length=300)


class PersonalFact(StrictModel):
    actor: Literal['player','character','third_party'] = 'player'
    category: Literal['music_genre','music_artist','music_song','hobby','food','name','major','career_goal']
    value: str = Field(min_length=1,max_length=100)
    attitude: Literal['LIKE','DISLIKE','LESS','DECLARE'] = 'LIKE'
    evidence: str = Field(min_length=2,max_length=300)


class SocialMeaning(StrictModel):
    kind: str = Field(min_length=1,max_length=64)
    evidence: str = Field(min_length=2,max_length=300)
    topic: str | None = Field(default=None,min_length=1,max_length=64)
    character_evidence: str | None = Field(default=None,min_length=2,max_length=300)


class EventMeaning(StrictModel):
    event_id: str = Field(min_length=1,max_length=80)
    outcome_id: str = Field(min_length=1,max_length=64)
    actor: Literal['player','shared']
    evidence: str = Field(min_length=3,max_length=300)


class ActivityMeaning(StrictModel):
    """Untrusted current-scene work, not a request to set game state."""
    event_id: str = Field(min_length=1,max_length=80)
    kind: Literal['OFFER_WORK','WORK','REVIEW','PARTICIPATE','ACKNOWLEDGE','DEFER']
    actor: Literal['player','shared','character','third_party'] | None = None
    mode: Literal['CURRENT','PERFORMED','FUTURE','HYPOTHETICAL','DENIED'] | None = None
    evidence: str = Field(min_length=2,max_length=300)
    character_evidence: str = Field(min_length=2,max_length=300)


class KnownPreference(PersonalFact):
    source_request_id: str


class DiscussionProposal(StrictModel):
    activity: ActivityMeaning | None = None
    event_progress: EventMeaning | None = None
    action_evidence: str | None = Field(default=None,min_length=2,max_length=300)
    personal_facts: list[PersonalFact] = Field(default_factory=list,max_length=4)
    social: SocialMeaning | None = None
    roles: list[RoleTerm] = Field(default_factory=list, max_length=3)
    topic: TopicTerm | None = None
    meeting: MeetingTerm | None = None
    reference: OfferReference | None = None
    movement: MovementMeaning | None = None
    scene: SceneMeaning | None = None
    offers: list[CharacterOffer] = Field(default_factory=list, max_length=4)


class SavedOffer(StrictModel):
    offer_id: str
    kind: Kind
    source_request_id: str
    roles: dict[str, str] = Field(default_factory=dict)
    topic: str | None = None
    appointment_id: str | None = None
    location_id: str | None = None
    status: Literal['PROPOSED', 'ACCEPTED', 'DECLINED', 'CANCELLED', 'SUPERSEDED'] = 'PROPOSED'


class Appointment(StrictModel):
    appointment_id: str
    proposer: Literal['player', 'character']
    participants: list[Literal['player', 'character']] = Field(default_factory=lambda: ['player', 'character'])
    purpose: Literal['project', 'study', 'casual', 'career', 'future'] | None = None
    anchor_day: int = Field(ge=0)
    day: int | None = Field(default=None, ge=0)
    minute: int | None = Field(default=None, ge=0, le=1439)
    time_band: Literal['morning', 'afternoon', 'evening', 'night'] | None = None
    location_id: str | None = None
    status: Literal['PROPOSED', 'ACCEPTED', 'CONFIRMED', 'CANCELLED', 'COMPLETED'] = 'PROPOSED'
    source_requests: list[str] = Field(default_factory=list)
    accepted_by: list[Literal['player', 'character']] = Field(default_factory=list)
    replaces_id: str | None = None
    revision: int = Field(default=1, ge=1)
    slot_sources: dict[str, str] = Field(default_factory=dict)


class DiscussionState(StrictModel):
    scene_event_id: str | None = None
    event_started_turn: int = Field(default=0,ge=0)
    conversation_topic: str | None = None
    last_question: str | None = None
    question_source: str | None = None
    unanswered_question: str | None = None
    last_player_question: str | None = None
    preferences: dict[str,KnownPreference] = Field(default_factory=dict)
    offers: list[SavedOffer] = Field(default_factory=list)
    appointments: list[Appointment] = Field(default_factory=list)
    role_commitments: dict[str, str] = Field(default_factory=dict)
    last_offer_request_id: str | None = None
    scene_phase: Literal['CONVERSATION', 'TRAVEL', 'AT_MEETING'] = 'CONVERSATION'
    active_appointment_id: str | None = None
