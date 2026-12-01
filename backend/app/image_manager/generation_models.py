from typing import Annotated
from pydantic import Field, model_validator
from app.media_api.schemas import ContractModel, Identifier, SemanticScene, CompositionBody


class GenerationSpec(ContractModel):
    element_id: Identifier
    purpose: str
    workflow_id: Identifier
    workflow_version: Identifier = 'v1'
    parameters: dict = Field(default_factory=dict)
    references: dict[str, Identifier] = Field(default_factory=dict)
    style_id: Identifier = 'experimental_photoreal_v1'


class ComposeRequest(ContractModel):
    candidate_id: Identifier
    owner_scope: Identifier
    owner_epoch: Annotated[int, Field(ge=1)]
    scene: SemanticScene
    body: CompositionBody
    generation: list[GenerationSpec] = Field(default_factory=list)

    @model_validator(mode='after')
    def matching_context(self):
        for key in ('session_id','state_version','scene_id','scene_revision'):
            if getattr(self.scene,key) != getattr(self.body,key):
                raise ValueError('Compose semantic/composition context mismatch')
        if len({spec.element_id for spec in self.generation}) != len(self.generation):
            raise ValueError('Duplicate generation targets')
        return self


class CancelGeneration(ContractModel):
    owner_scope: Identifier
    owner_epoch: Annotated[int, Field(ge=1)]
