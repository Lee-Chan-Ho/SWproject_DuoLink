"""Public session API schemas. Only the server creates game state."""
from pydantic import Field

from app.schemas.game import GameState, StoredMessage, StrictModel
from app.schemas.final_state import PlayerProfile


class CreateSessionRequest(StrictModel):
    profile: PlayerProfile | None = None
    # world_id selects a registered scenario; server picks the latest version.
    world_id: str = Field(default='test_world', min_length=1, max_length=128)


class CreateSessionResponse(StrictModel):
    state: GameState
    session_token: str


class MessagePage(StrictModel):
    messages: list[StoredMessage]
    next_before_id: int | None = None


class ValidationIssue(StrictModel):
    loc: list[str | int]
    type: str


class ErrorDetail(StrictModel):
    code: str
    message: str
    issues: list[ValidationIssue] | None = None


class ErrorResponse(StrictModel):
    detail: ErrorDetail
