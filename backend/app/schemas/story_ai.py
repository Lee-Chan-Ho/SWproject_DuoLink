"""Internal AI output. The response is a proposal, never authoritative game state."""
from typing import Literal
from pydantic import Field, field_validator
from app.schemas.game import StrictModel


class StoryAIResponse(StrictModel):
    player_intent: Literal['CHAT', 'ASK', 'INVITE', 'ACCEPT', 'DECLINE', 'MOVE', 'CONFESS', 'MEMORY', 'OTHER']
    character_reaction: Literal['NONE', 'ACCEPT', 'DECLINE', 'UNDECIDED']
    emotion: Literal['neutral', 'happy', 'sad', 'angry', 'shy', 'surprised']
    reply: str = Field(min_length=1, max_length=300)

    @field_validator('reply')
    @classmethod
    def check_reply(cls, value):
        value = value.strip()
        if not value or '\x00' in value or '<think>' in value.lower() or '</think>' in value.lower():
            raise ValueError('invalid dialogue')
        return value


class MemoryFact(StrictModel):
    fact_type: Literal['player_name', 'favorite_food', 'likes', 'preference', 'exam_time']
    content: str = Field(min_length=1, max_length=160)


class StoredMemory(MemoryFact):
    source_message_id: int = Field(ge=1)
