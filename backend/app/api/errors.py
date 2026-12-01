"""Stable public errors; do not expose SQL, credentials or invalid raw input."""
import logging
import sqlite3

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.database.store import AccessDenied, RequestConflict, SessionEnded, SessionNotFound, StateConflict

from app.services.scenario_loader import ScenarioUnavailable
from app.services.ollama_provider import StoryAIUnavailable, StoryAIInvalidResponse, StoryAIContextTooLarge

logger = logging.getLogger(__name__)


def install_error_handlers(app: FastAPI):
    mapping = {
        StoryAIUnavailable: (503, 'STORY_AI_UNAVAILABLE', 'AI에 연결할 수 없거나 처리 중입니다. 같은 요청으로 다시 시도해 주세요.'),
        StoryAIInvalidResponse: (502, 'STORY_AI_INVALID_RESPONSE', 'AI 응답 형식이 올바르지 않습니다. 같은 요청으로 다시 시도해 주세요.'),
        StoryAIContextTooLarge: (422, 'STORY_CONTEXT_TOO_LARGE', '현재 입력 및 설정이 AI 문맥 한도를 초과합니다. 입력을 줄이거나 설정을 확인해 주세요.'),
        ScenarioUnavailable: (409, 'SCENARIO_UNAVAILABLE', '저장 당시 시나리오 버전을 찾을 수 없거나 내용이 변경되었습니다.'),
        SessionNotFound: (404, 'SESSION_NOT_FOUND', '세션을 찾을 수 없습니다.'),
        AccessDenied: (404, 'SESSION_NOT_FOUND', '세션을 찾을 수 없습니다.'),
        RequestConflict: (409, 'REQUEST_CONFLICT', '같은 요청 ID에 다른 내용이 사용되었습니다.'),
        StateConflict: (409, 'STATE_CONFLICT', '게임 상태가 변경되었습니다. 최신 상태를 조회해 주세요.'),
        SessionEnded: (409, 'SESSION_ENDED', '이미 종료된 게임입니다.'),
    }

    async def domain_error(request: Request, exc: Exception):
        status_code, code, message = mapping[type(exc)]
        return JSONResponse(status_code=status_code, content={'detail': {'code': code, 'message': message}},
                            headers={'Cache-Control': 'no-store'})

    for error_type in mapping:
        app.add_exception_handler(error_type, domain_error)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={'detail': {
            'code': 'VALIDATION_ERROR', 'message': '입력 형식이 올바르지 않습니다.',
            'issues': [{'loc': list(error['loc']), 'type': error['type']} for error in exc.errors()],
        }})

    @app.exception_handler(sqlite3.Error)
    async def database_error(request: Request, exc: sqlite3.Error):
        # The transaction context manager rolls back before this handler runs.
        logger.error('SQLite operation failed: %s', type(exc).__name__)
        return JSONResponse(status_code=503, content={'detail': {
            'code': 'DATABASE_ERROR', 'message': '저장소에 문제가 발생했습니다. 동일 요청으로 다시 시도해 주세요.'
        }}, headers={'Cache-Control': 'no-store'})
