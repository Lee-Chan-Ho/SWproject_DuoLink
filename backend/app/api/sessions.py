"""Session, turn and LOG routes; DB mutations only through GameStore."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.services.scenario_loader import ScenarioRegistry, ScenarioUnavailable
from app.database.store import AccountGameAccess, GameAccess, GameStore
from app.image_manager.repository import RepositoryError
from app.media_api.access import MediaAccess
from app.schemas.common import TurnRequest
from app.schemas.game import GameState, TurnResult
from app.schemas.session import CreateSessionRequest, CreateSessionResponse, ErrorResponse, MessagePage
from app.services.story_turn import StoryTurnProcessor

router = APIRouter(prefix='/sessions', tags=['sessions'])
account_router = APIRouter(prefix='/account/game', tags=['account game'])
bearer = HTTPBearer(auto_error=False)

COMMON_ERRORS = {
    422: {'model': ErrorResponse, 'description': 'Invalid request'},
    503: {'model': ErrorResponse, 'description': 'Database or Story AI unavailable'},
}
PROTECTED_ERRORS = COMMON_ERRORS | {
    401: {'model': ErrorResponse, 'description': 'Bearer token required'},
    404: {'model': ErrorResponse, 'description': 'Session unavailable'},
}


def store_dependency(request: Request) -> GameStore:
    return request.app.state.game_store


async def account_owner(request: Request) -> AccountGameAccess | None:
    if not request.app.state.firebase_game_accounts:
        return None
    try:
        actor = await MediaAccess(request.app.state.repository, request.app.state.session_verifier).session(request, capability='media:read')
    except RepositoryError as error:
        raise HTTPException(error.status, detail={'code': error.code, 'message': '게임 계정 권한을 확인해 주세요.'},
                            headers={'Cache-Control': 'no-store'}) from error
    return AccountGameAccess(actor.principal_id, actor.owner_scope, actor.owner_epoch)


Owner = Annotated[AccountGameAccess | None, Depends(account_owner)]


def session_token(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)], owner: Owner) -> GameAccess:
    if owner is not None:
        return owner
    if credentials is None or not credentials.credentials or len(credentials.credentials) > 256:
        raise HTTPException(status_code=401, detail={
            'code': 'AUTH_REQUIRED', 'message': '세션 접근 토큰이 필요합니다.'
        }, headers={'WWW-Authenticate': 'Bearer'})
    return credentials.credentials


def scenario_dependency(request: Request) -> ScenarioRegistry:
    return request.app.state.scenarios


Scenarios = Annotated[ScenarioRegistry, Depends(scenario_dependency)]
Store = Annotated[GameStore, Depends(store_dependency)]
Token = Annotated[GameAccess, Depends(session_token)]


@account_router.get('/latest')
def latest_game(response: Response, store: Store, owner: Owner):
    response.headers['Cache-Control'] = 'private, no-store'
    return {'session_id': store.latest_owned_session(owner) if owner is not None else None}


@router.post('', response_model=CreateSessionResponse, status_code=status.HTTP_201_CREATED,
             responses=COMMON_ERRORS | {404: {'model': ErrorResponse, 'description': 'Unknown world'}})
def create_session(body: CreateSessionRequest, response: Response, store: Store, scenarios: Scenarios, owner: Owner):
    try:
        if owner is not None and body.world_id != 'duolink_final':
            raise HTTPException(404, detail={'code': 'WORLD_NOT_FOUND', 'message': '등록된 세계관이 아닙니다.'})
        if body.world_id=='duolink_final' and body.profile is None:
            raise HTTPException(status_code=422,detail={'code':'PROFILE_REQUIRED','message':'최종 시나리오에는 플레이어 이름이 필요합니다.'})
        if body.world_id!='duolink_final' and body.profile is not None:
            raise HTTPException(status_code=422,detail={'code':'PROFILE_SCENARIO_ONLY','message':'해당 시나리오는 프로필 설정을 지원하지 않습니다.'})
        initial = scenarios.initial_state(body.world_id,profile=body.profile)
    except ScenarioUnavailable:
        raise HTTPException(status_code=404, detail={
            'code': 'WORLD_NOT_FOUND', 'message': '등록된 세계관이 아닙니다.'
        })
    state, token = store.create_session(initial, owner)
    response.headers['Cache-Control'] = 'no-store'
    return CreateSessionResponse(state=public_state(state), session_token='firebase-account' if owner is not None else token)


@router.get('/{session_id}', response_model=GameState, responses=PROTECTED_ERRORS | {409: {'model': ErrorResponse, 'description': 'Scenario version unavailable'}})
def get_session(session_id: str, store: Store, token: Token, scenarios: Scenarios):
    state = store.get_state(session_id, token)
    scenarios.for_state(state)
    return public_state(state)


@router.post('/{session_id}/turns', response_model=TurnResult,
             responses=PROTECTED_ERRORS | {409: {'model': ErrorResponse, 'description': 'Turn conflict, ended session or unavailable scenario'},
                                           502: {'model': ErrorResponse, 'description': 'Invalid Story AI output'}})
def submit_turn(session_id: str, body: TurnRequest, store: Store, token: Token, scenarios: Scenarios, request: Request):
    prepared = store.prepare_turn(session_id, token, body)
    if isinstance(prepared, TurnResult):
        return prepared
    bundle = scenarios.for_state(prepared)
    processor = request.app.state.story_processor
    if prepared.world_id=='duolink_final':
        from app.services.final_turn import FinalTurnProcessor
        from app.services.ollama_provider import StoryAIUnavailable
        if not isinstance(processor,StoryTurnProcessor): raise StoryAIUnavailable('final proposal provider required')
        processor=FinalTurnProcessor(processor.provider)
    if isinstance(processor, StoryTurnProcessor):
        history, memories = store.story_context(session_id, token, prepared,
            history_messages=2*getattr(processor.provider,'history_turns',6))
        approved_state, reply, new_memories = processor.process(prepared, body, bundle, history, memories)
        result = store.commit_turn(session_id, token, body, approved_state, reply, new_memories,narration_bundle=bundle)
        if (prepared.world_id == 'duolink_final' and isinstance(token, AccountGameAccess)
                and getattr(request.app.state, 'final_scene_generation', False)):
            from app.image_manager.final_generation import enqueue_background
            enqueue_background(request.app.state, token, prepared, approved_state, bundle)
        return result
    approved_state, reply = processor.process(prepared, body)
    return store.commit_turn(session_id, token, body, approved_state, reply,narration_bundle=bundle)


@router.get('/{session_id}/messages', response_model=MessagePage, responses=PROTECTED_ERRORS)
def get_messages(session_id: str, store: Store, token: Token,
                 limit: Annotated[int, Query(ge=1, le=100)] = 30,
                 before_id: Annotated[int | None, Query(ge=1)] = None):
    # Read one additional row to determine whether an older page exists.
    # GameStore allows at most 100 messages, so use a second one-row query at the boundary.
    messages = store.list_messages(session_id, token, limit=limit, before_id=before_id)
    next_before_id = None
    if len(messages) == limit:
        older = store.list_messages(session_id, token, limit=1, before_id=messages[0].message_id)
        if older:
            next_before_id = messages[0].message_id
    return MessagePage(messages=messages, next_before_id=next_before_id)


def public_state(state):
    return GameState.model_validate({k:v for k,v in state.model_dump().items() if k in GameState.model_fields})
