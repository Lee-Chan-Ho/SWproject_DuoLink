"""Persistent game state; story-specific rules are handled by Game Director later."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Scene(StrictModel):
    location_id: str = Field(min_length=1)
    character_id: str = Field(min_length=1)
    emotion: str = 'neutral'
    revision: int = Field(default=0, ge=0)


class Story(StrictModel):
    active_event_id: str | None = None
    event_status: dict[str, Literal['LOCKED', 'ACTIVE', 'COMPLETED']] = Field(default_factory=dict)
    event_results: dict[str, str] = Field(default_factory=dict)
    ending_id: Literal['NORMAL', 'BAD', 'HAPPY'] | None = None

    @model_validator(mode='after')
    def check_active(self):
        active = [key for key, value in self.event_status.items() if value == 'ACTIVE']
        if active != ([] if self.active_event_id is None else [self.active_event_id]):
            raise ValueError('active event does not match event status')
        if self.ending_id is not None and active:
            raise ValueError('ended story cannot have an active event')
        return self


class Relationship(StrictModel):
    affection: int = Field(default=50, ge=0, le=100)
    trust: int = Field(default=50, ge=0, le=100)
    status: Literal['NEW', 'ACQUAINTED', 'FRIENDS', 'DATING', 'BROKEN_UP', 'ENGAGED'] = 'NEW'


class PendingAction(StrictModel):
    action_id: str
    action_type: str
    target_id: str
    status: Literal['PROPOSED', 'ACCEPTED'] = 'PROPOSED'


class GameState(StrictModel):
    session_id: str = Field(min_length=1)
    state_version: int = Field(default=0, ge=0)
    world_id: str = Field(min_length=1)
    # world_id is the scenario identifier (existing API name retained).
    scenario_version: int = Field(default=1, ge=1)
    scenario_digest: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    scene: Scene
    story: Story
    relationships: dict[str, Relationship]
    pending_actions: list[PendingAction] = Field(default_factory=list)

    @model_validator(mode='after')
    def check_character(self):
        if self.scene.character_id not in self.relationships:
            raise ValueError('scene character must have a relationship state')
        return self


class ChatMessage(StrictModel):
    speaker: Literal['PLAYER', 'CHARACTER']
    character_id: str | None = None
    content: str = Field(min_length=1, max_length=8000)

    @model_validator(mode='after')
    def check_speaker(self):
        if (self.speaker == 'CHARACTER') != bool(self.character_id):
            raise ValueError('character_id must be set only for character messages')
        return self


class StoredMessage(ChatMessage):
    message_id: int
    turn_id: str
    created_at: str


class TurnResult(StrictModel):
    turn_id: str
    state_version: int = Field(ge=1)
    messages: list[StoredMessage]
    scene: Scene
    story: Story
