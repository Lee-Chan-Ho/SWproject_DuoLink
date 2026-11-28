from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Identifier = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Layer = Literal["BACKGROUND", "BACK_EFFECT", "CHARACTER", "FOREGROUND", "SCREEN_EFFECT"]


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, allow_inf_nan=False)


class ContextKey(ContractModel):
    session_id: Identifier
    state_version: Annotated[int, Field(ge=0)]
    scene_id: Identifier
    scene_revision: Annotated[int, Field(ge=0)]


class LogicalSize(ContractModel):
    width: Literal[1920] = 1920
    height: Literal[1080] = 1080


class CompositionElement(ContractModel):
    element_id: Identifier
    asset_id: Identifier
    layer: Layer
    anchor: Literal["center", "bottom_center"]
    x: Annotated[float, Field(ge=0, le=1)]
    y: Annotated[float, Field(ge=0, le=1)]
    scale: Annotated[float, Field(gt=0)]
    reference_height: Annotated[float, Field(gt=0)]
    z_index: int
    visible: bool
    intent_hash: Digest | None = None


class CompositionBody(ContextKey):
    schema_version: Literal["1.1"] = "1.1"
    render_mode: Literal["LAYERED", "FULL_CG"]
    logical_size: LogicalSize = Field(default_factory=LogicalSize)
    elements: list[CompositionElement]
    full_cg_asset_id: Identifier | None
    pending_job_ids: list[Identifier] = Field(default_factory=list)
    fallback_used: bool = False

    @model_validator(mode="after")
    def check_mode(self) -> Self:
        identifiers = [element.element_id for element in self.elements]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("Duplicate element_id")
        if self.render_mode == "FULL_CG":
            if self.full_cg_asset_id is None or self.elements:
                raise ValueError("FULL_CG requires one full CG and no layered elements")
        elif self.full_cg_asset_id is not None or not any(e.layer == "BACKGROUND" for e in self.elements):
            raise ValueError("LAYERED requires a background and no full CG")
        return self


class SceneComposition(CompositionBody):
    context_id: Identifier
    composition_id: Identifier
    composition_revision: Annotated[int, Field(ge=1)]


class SceneCharacter(ContractModel):
    character_id: Identifier
    appearance_id: Identifier
    emotion: str
    outfit_id: Identifier | None
    pose: str | None


class SemanticScene(ContextKey):
    location_id: Identifier
    time_of_day: str
    characters: list[SceneCharacter]
    event_id: Identifier | None
    ending_id: Identifier | None
    generation_allowed: bool


class GameMessage(ContractModel):
    message_id: Identifier
    speaker: Literal["PLAYER", "CHARACTER"]
    character_id: Identifier | None = None
    content: Annotated[str, Field(min_length=1, max_length=16000)]
    sequence: Annotated[int, Field(ge=0)]


class GameSnapshot(ContractModel):
    request_id: Identifier
    turn_id: Identifier
    context_id: Identifier
    session_id: Identifier
    state_version: Annotated[int, Field(ge=0)]
    messages: list[GameMessage]
    scene: SemanticScene
    composition: SceneComposition

    @model_validator(mode="after")
    def check_context(self) -> Self:
        if (self.context_id != self.composition.context_id
                or self.session_id != self.scene.session_id
                or self.state_version != self.scene.state_version
                or self.scene.model_dump(include=set(ContextKey.model_fields))
                != self.composition.model_dump(include=set(ContextKey.model_fields))):
            raise ValueError("Snapshot context mismatch")
        return self


class GenerationIntent(ContractModel):
    target_element_id: Identifier
    intent_hash: Digest
    purpose: Literal["BACKGROUND", "CHARACTER", "CHARACTER_VARIANT", "EVENT", "POSTPROCESS"]
    workflow_id: Identifier
    workflow_version: Identifier


GenerationStatus = Literal[
    "QUEUED", "CLAIMED", "SUBMITTING", "RUNNING", "POSTPROCESSING", "REVIEW_PENDING", "READY",
    "SUBMISSION_UNKNOWN", "RECONCILING", "TIMED_OUT", "FAILED", "REJECTED", "CANCELLED",
]


class ImageJobRequest(ContextKey):
    request_id: Identifier
    context_id: Identifier
    purpose: Literal["BACKGROUND", "CHARACTER", "CHARACTER_VARIANT", "EVENT", "POSTPROCESS"]
    target_element_id: Identifier
    reference_asset_ids: list[Identifier] = Field(default_factory=list)


class ImageJobResult(ContextKey):
    job_id: Identifier
    context_id: Identifier
    status: GenerationStatus
    asset_ids: list[Identifier]
    retryable: bool
    last_error: str | None
    quality_review_id: Identifier | None
    cancel_version: Annotated[int, Field(ge=0)]


class PrepareRequest(ContractModel):
    candidate_id: Identifier
    owner_scope: Identifier
    owner_epoch: Annotated[int, Field(ge=1)]
    body: CompositionBody
    generation_intents: list[GenerationIntent] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_intents(self) -> Self:
        targets = [intent.target_element_id for intent in self.generation_intents]
        if len(set(targets)) != len(targets):
            raise ValueError("Duplicate generation target")
        if self.body.render_mode == "FULL_CG":
            if any(intent.target_element_id != "full_cg" or intent.purpose != "EVENT"
                   for intent in self.generation_intents):
                raise ValueError("FULL_CG generation must target full_cg with EVENT purpose")
            return self
        elements = {element.element_id: element for element in self.body.elements}
        for intent in self.generation_intents:
            element = elements.get(intent.target_element_id)
            if element is None or element.intent_hash != intent.intent_hash:
                raise ValueError("Generation intent must match a prepared element")
        return self


class PreparedComposition(ContractModel):
    candidate_id: Identifier
    payload_hash: Digest


class CommitEvent(ContextKey):
    commit_event_id: Identifier
    context_id: Identifier
    candidate_id: Identifier
    payload_hash: Digest
    owner_scope: Identifier
    owner_epoch: Annotated[int, Field(ge=1)]
    generation_intents: list[GenerationIntent] = Field(default_factory=list)


class CommitReceipt(ContractModel):
    commit_event_id: Identifier
    context_id: Identifier
    status: Literal["APPLIED", "CANCELLED"]
    composition_id: Identifier | None
    composition_revision: int | None


class RegisterScope(ContractModel):
    scope_id: Identifier
    kind: Literal["SESSION", "USER"]
    principal_id: Identifier
    auth_epoch: Annotated[int, Field(ge=0)] = 0


class ElementPatch(ContractModel):
    owner_epoch: Annotated[int, Field(ge=1)]
    expected_head_revision: Annotated[int, Field(ge=1)]
    element_id: Identifier
    expected_asset_id: Identifier
    expected_intent_hash: Digest
    new_asset_id: Identifier


class AssetPolicy(ContractModel):
    visibility: Literal["PRIVATE", "PUBLIC"] = "PRIVATE"
    review_status: Literal["NOT_REQUESTED", "PENDING", "APPROVED", "REJECTED"] = "NOT_REQUESTED"
    quality_status: Literal["UNCHECKED", "ACCEPTED", "REJECTED"] = "UNCHECKED"
    reuse_scope: Literal["NONE", "OWNER", "PUBLIC"] = "NONE"

    @model_validator(mode="after")
    def public_requires_approval(self) -> Self:
        if self.visibility == "PUBLIC" and (
            self.review_status != "APPROVED" or self.quality_status != "ACCEPTED" or self.reuse_scope != "PUBLIC"
        ):
            raise ValueError("Public assets require independent quality and share approvals")
        return self
