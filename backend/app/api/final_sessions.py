"""Explicit opt-in additive API. Default legacy API operation set is unchanged."""
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, TypeAdapter, ValidationError
from starlette.concurrency import run_in_threadpool
import base64
import binascii
import logging
import os
from pathlib import Path
from typing import Literal
from app.api.sessions import Owner,Store,Token,Scenarios
from app.schemas.final_state import FinalGameState,FinalRuntime,ProfileUpdate,ProfileResult,FinalSnapshot
from app.database.store import AccountGameAccess, SessionNotFound
from app.database.final_store import update_profile
from app.image_manager.final_artwork import local_image, local_slots
from app.image_manager.repository import RepositoryError
from app.services.final_scene import final_scene
from app.services.story_artwork import ArtworkUnavailable, configured_artwork, scene_slots
from app.services.final_voice import capture_first_greeting, configured_heroine, configured_voice, synthesize_heroine, synthesize_voice, voice_error
from app.services.story_voice import story_voice_sources

router=APIRouter(prefix='/sessions',tags=['final story'])
account_voice_router=APIRouter(prefix='/account/game',tags=['account game'])
logger = logging.getLogger(__name__)


class VoiceSampleRequest(BaseModel, extra='forbid'):
    reference: str = Field(min_length=1, max_length=3_841_000)
    transcript: str = Field(min_length=1, max_length=500)


class VoicePreviewRequest(VoiceSampleRequest):
    preview: str = Field(min_length=1, max_length=160)


class VoiceRequest(VoiceSampleRequest):
    preview: str | None = Field(default=None, min_length=1, max_length=160)
    context_id: str | None = Field(default=None, max_length=100)
    message_id: str | None = Field(default=None, pattern=r'^bmsg_[0-9]{1,20}$')


class HeroineVoiceRequest(BaseModel, extra='forbid'):
    speaker: Literal['CHARACTER']
    context_id: str = Field(min_length=1, max_length=100)
    message_id: str = Field(pattern=r'^(?:final_opening|bmsg_[0-9]{1,20})$')


voice_request = TypeAdapter(VoiceRequest | HeroineVoiceRequest)


def local_voice_request(request: Request) -> bool:
    hosts = {'127.0.0.1', 'localhost', '::1'}
    return bool(request.client and request.client.host in hosts and request.url.hostname in hosts
                and not request.headers.get('forwarded') and not request.headers.get('x-forwarded-for'))


def live_heroine_allowed(request: Request) -> bool:
    return local_voice_request(request) or os.getenv('DUOLINK_REMOTE_NPC_VOICE') == '1'


@router.get('/{session_id}/final/voice')
def final_voice_status(session_id: str, request: Request, store: Store, token: Token):
    if not isinstance(store.get_state(session_id, token), FinalGameState):
        raise SessionNotFound(session_id)
    return voice_status(request)


@account_voice_router.get('/voice')
def account_voice_status(request: Request, response: Response, owner: Owner):
    response.headers['Cache-Control'] = 'private, no-store'
    return voice_status(request)


def voice_status(request: Request):
    local = local_voice_request(request)
    engine = configured_voice() if local else None
    result = {'available': engine is not None}
    if engine is not None and engine.adapter is not None:
        result['player_model'] = 'v1'
    if live_heroine_allowed(request) and configured_heroine() is not None:
        result.update(heroine_available=True, heroine_mode='v2')
    elif shared_voice(lambda source: source.has_clips()):
        result.update(heroine_available=True, heroine_mode='saved')
    return result


def require_local_voice(request: Request):
    if not local_voice_request(request):
        raise voice_error(403, '같은 로컬 게임 화면에서만 음성 복제를 사용할 수 있어요.')
    require_voice_origin(request)


def require_voice_origin(request: Request):
    if (request.headers.get('origin') != f'{request.url.scheme}://{request.url.netloc}'
            or request.headers.get('content-type') != 'application/json'):
        raise voice_error(403, '같은 게임 화면에서만 음성을 요청할 수 있어요.')


def shared_voice(read):
    for configure in story_voice_sources():
        try:
            result = read(configure())
            if result:
                return result
        except Exception as error:
            logger.warning('Story voice asset lookup failed (%s)', type(error).__name__)


async def read_voice_body(request: Request):
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > 3_850_000:
            raise voice_error(413, '녹음 파일이 너무 커요.')
        data.extend(chunk)
    return data


async def player_voice_response(body: VoiceSampleRequest, line: str):
    engine = configured_voice()
    if engine is None:
        raise voice_error(503, '로컬 음성 모델이 아직 연결되지 않았어요.')
    try:
        recording = base64.b64decode(body.reference, validate=True)
    except (binascii.Error, ValueError) as error:
        raise voice_error(422, '녹음 또는 대사 형식을 확인해 주세요.') from error
    wav = await run_in_threadpool(synthesize_voice, engine, recording, body.transcript, line)
    return Response(wav, media_type='audio/wav', headers={'Cache-Control': 'private, no-store'})


@account_voice_router.post('/voice/preview')
async def account_voice_preview(request: Request, owner: Owner):
    require_local_voice(request)
    data = await read_voice_body(request)
    try:
        body = VoicePreviewRequest.model_validate_json(data)
    except ValidationError as error:
        raise voice_error(422, '녹음 또는 대사 형식을 확인해 주세요.') from error
    if not body.preview.strip():
        raise voice_error(422, '미리 듣고 싶은 문장을 입력해 주세요.')
    return await player_voice_response(body, body.preview.strip())


@account_voice_router.post('/voice/npc-preview')
async def account_npc_voice_preview(request: Request, owner: Owner):
    require_voice_origin(request)
    return await heroine_voice_response('안녕하세요. 한서윤이에요. 우리 이야기, 같이 시작해 볼까요?', request)


async def heroine_voice_response(line: str, request: Request, *, first_greeting: bool = False):
    wav = await run_in_threadpool(shared_voice, lambda source: source.find(line))
    if wav is not None:
        return Response(wav, media_type='audio/wav', headers={'Cache-Control': 'private, no-store'})
    if not live_heroine_allowed(request):
        raise HTTPException(404, detail={'code': 'FINAL_VOICE_CLIP_MISSING', 'message': '이 문장의 사전 녹음이 없어요.'})
    heroine = configured_heroine()
    if heroine is None:
        raise HTTPException(503, detail={'code': 'FINAL_VOICE_V2_UNAVAILABLE', 'message': '한서윤 음성을 사용할 수 없어요.'},
                            headers={'Cache-Control': 'private, no-store'})
    wav = await run_in_threadpool(synthesize_heroine, heroine, line)
    capture_directory = os.getenv('DUOLINK_FIRST_GREETING_CAPTURE')
    if (first_greeting and capture_directory and local_voice_request(request)
            and line == FinalRuntime.model_fields['opening_reply'].default):
        try:
            await run_in_threadpool(capture_first_greeting, Path(capture_directory), line, wav)
        except OSError as error:
            logger.warning('First greeting capture failed (%s)', type(error).__name__)
    return Response(wav, media_type='audio/wav', headers={'Cache-Control': 'private, no-store'})


@router.post('/{session_id}/final/voice')
async def final_voice(session_id: str, request: Request, store: Store, token: Token, scenarios: Scenarios):
    require_voice_origin(request)
    state = store.get_state(session_id, token)
    if not isinstance(state, FinalGameState):
        raise SessionNotFound(session_id)
    data = await read_voice_body(request)
    try:
        body = voice_request.validate_json(data)
    except ValidationError as error:
        raise voice_error(422, '녹음 또는 대사 형식을 확인해 주세요.') from error
    if isinstance(body, HeroineVoiceRequest):
        if state.scene.character_id != 'character_01' or body.context_id != final_scene(state, scenarios.for_state(state))['context_id']:
            raise voice_error(409, '현재 장면을 다시 확인해 주세요.')
        if body.message_id == 'final_opening':
            line = state.final_story.opening_reply
        else:
            line = next((message.content for message in store.list_messages(session_id, token, limit=2)
                         if message.speaker == 'CHARACTER' and message.character_id == state.scene.character_id
                         and f'bmsg_{message.message_id}' == body.message_id), '')
        if not line:
            raise voice_error(409, '현재 장면의 한서윤 대사를 찾을 수 없어요.')
        return await heroine_voice_response(line, request, first_greeting=body.message_id == 'final_opening')
    require_local_voice(request)
    if body.preview is not None and body.preview.strip() and body.message_id is None and body.context_id is None:
        line = body.preview.strip()
    elif body.preview is None and body.message_id and body.context_id == final_scene(state, scenarios.for_state(state))['context_id']:
        messages = store.list_messages(session_id, token, limit=2)
        line = next((message.content for message in messages if message.speaker == 'PLAYER'
                     and f'bmsg_{message.message_id}' == body.message_id), '')
        if not line:
            raise voice_error(409, '현재 장면의 플레이어 대사를 찾을 수 없어요.')
    else:
        raise voice_error(409, '현재 장면을 다시 확인해 주세요.')
    return await player_voice_response(body, line)

@router.get('/{session_id}/final',response_model=FinalSnapshot)
def get_final(session_id:str,store:Store,token:Token,scenarios:Scenarios):
    state=store.get_state(session_id,token);bundle=scenarios.for_state(state)
    if not isinstance(state,FinalGameState): raise SessionNotFound(session_id)
    from app.services.final_scene import final_snapshot
    return final_snapshot(state,bundle)


@router.get('/{session_id}/final/artwork/{context_id}')
def get_artwork(session_id: str, context_id: str, request: Request, store: Store, token: Token, scenarios: Scenarios,
                response: Response, slot: str | None = None):
    state = store.get_state(session_id, token)
    if not isinstance(state, FinalGameState):
        raise SessionNotFound(session_id)
    scene = final_scene(state, scenarios.for_state(state))
    if context_id != scene["context_id"]:
        raise HTTPException(409, detail={"code": "STALE_ARTWORK", "message": "장면이 변경되었습니다."})
    headers = {"Cache-Control": "private, no-store"}
    response.headers.update(headers)
    private, pending = {}, False
    if isinstance(token, AccountGameAccess):
        assets = request.app.state.assets
        try:
            private, pending = local_slots(assets, token, session_id, scene)
        except RepositoryError:
            private = {}
    artwork, items, slots = None, {}, {}
    catalog_unavailable = False
    try:
        artwork = configured_artwork()
        items = artwork.items() if artwork is not None and not scene["remote"] else {}
        slots = scene_slots(scene, items)
    except ArtworkUnavailable:
        catalog_unavailable = True
    if 'cg' in slots:
        private, pending = {}, False
    if slot is None and (private or pending or not catalog_unavailable):
        manifest = {**slots, **{key: f"local:{row['asset_id']}:{row['version']}" for key, row in private.items()}}
        return {"slots": manifest, **({"pending": True} if pending else {})}
    if slot in private:
        row = private[slot]
        content = local_image(assets, row)
        if content is not None:
            current = store.get_state(session_id, token)
            if final_scene(current, scenarios.for_state(current))['context_id'] != context_id:
                raise HTTPException(409, detail={"code": "STALE_ARTWORK", "message": "장면이 변경되었습니다."}, headers=headers)
            try:
                fresh, _ = local_slots(assets, token, session_id, scene)
            except RepositoryError:
                fresh = {}
            if fresh.get(slot) == row:
                return Response(content, media_type="image/png", headers=headers)
    if slot in slots:
        try:
            return Response(artwork.image(items[slots[slot]]), media_type="image/png", headers=headers)
        except ArtworkUnavailable:
            catalog_unavailable = True
    if catalog_unavailable:
        raise HTTPException(503, detail={"code": "ARTWORK_UNAVAILABLE", "message": "장면 이미지를 불러오지 못했습니다."}, headers=headers)
    raise HTTPException(404, detail={"code": "ARTWORK_NOT_FOUND", "message": "장면 이미지가 없습니다."}, headers=headers)

@router.post('/{session_id}/profile',response_model=ProfileResult)
def set_profile(session_id:str,body:ProfileUpdate,store:Store,token:Token,scenarios:Scenarios):
    state=store.get_state(session_id,token);scenarios.for_state(state)
    return update_profile(store,session_id,token,body)
