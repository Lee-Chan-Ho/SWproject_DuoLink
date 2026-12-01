from typing import Annotated, Literal
from pydantic import Field,field_validator
from app.media_api.schemas import ContractModel, Identifier

CONSENT_VERSION='server-voice-v1'


class RegisterVoice(ContractModel):
    request_id: Identifier
    sample_id: Identifier
    expected_revision: Annotated[int,Field(ge=0)]
    consent_version: Literal['server-voice-v1']
    server_storage_and_synthesis_consent: Literal[True]
    audio_base64: Annotated[str,Field(min_length=60,max_length=14_000_000)]
    reference_text: Annotated[str,Field(max_length=2000)]=''

    @field_validator('server_storage_and_synthesis_consent',mode='before')
    @classmethod
    def explicit_consent(cls,value):
        if value is not True:raise ValueError('Explicit boolean consent required')
        return value


class SynthesizeVoice(ContractModel):
    request_id: Identifier
    profile_id: Identifier
    profile_version: Annotated[int,Field(ge=1)]
    session_id: Identifier
    context_id: Identifier
    message_id: Identifier
    text: Annotated[str,Field(min_length=1,max_length=2000)]
    # Development client confirmation is not a verified B commit/outbox.
    source: Literal['DEVELOPMENT_CONFIRMED']


class DeleteVoice(ContractModel):
    expected_version: Annotated[int,Field(ge=1)]


class CancelVoiceRequest(ContractModel):
    request_id: Identifier
