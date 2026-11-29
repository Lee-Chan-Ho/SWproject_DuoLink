"""Shared API schemas. Game state and Story AI schemas follow in later stages."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"] = "ok"
    service: Literal["duolink-backend"] = "duolink-backend"
    version: str


class TurnRequest(BaseModel):
    """Validated request for the game turn endpoint."""

    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    request_id: str = Field(min_length=1, max_length=128)
    expected_state_version: int = Field(ge=0)
    message: str = Field(min_length=1, max_length=4000)
