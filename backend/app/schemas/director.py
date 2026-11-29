"""Untrusted structured proposals. IDs and state transitions are checked in Python."""
from typing import Literal
from pydantic import Field
from app.schemas.game import StrictModel
from app.schemas.story_ai import StoryAIResponse


class ActionProposal(StrictModel):
    type: Literal['NONE', 'BOND', 'HURT', 'INVITE', 'OFFER', 'ACCEPT', 'DECLINE', 'MOVE', 'CONFESS', 'BREAKUP', 'PROPOSE', 'FINISH']
    target_id: str | None = Field(max_length=64)


class DirectorProposal(StoryAIResponse):
    action: ActionProposal
    event_outcome: str | None = Field(max_length=64)
