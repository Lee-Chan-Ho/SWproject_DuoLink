"""Stable public errors; do not expose SQL, credentials or invalid raw input."""
import logging
import sqlite3

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.database.store import AccessDenied, RequestConflict, SessionEnded, SessionNotFound, StateConflict

from app.services.scenario_loader import ScenarioUnavailable
from app.services.ollama_provider import StoryAIUnavailable, StoryAIInvalidResponse, StoryAIContextTooLarge
from app.services.openai_provider import OpenAIProviderError, OpenAIOutputError
from app.services.final_safety import UnsafeContent,SafetyUnavailable,ReportedExperienceRejected
from app.services.final_suggestions import SuggestionBusy

logger = logging.getLogger(__name__)


def install_error_handlers(app: FastAPI):
    mapping = {
        ReportedExperienceRejected: (502,'CONTENT_REJECTED','다른 사람에게 들은 말 때문에 속상한 상황이군요. 안전성 검사로 원문을 저장하지 않았습니다. 그 표현을 반복하지 않고 상황과 기분만 이야기해 주세요.'),
        UnsafeContent: (502,'CONTENT_REJECTED','안전한 대화 범위에서 다시 이야기해 주세요.'),
        SafetyUnavailable: (503,'SAFETY_UNAVAILABLE','안전성을 확인하지 못했습니다. 잠시 후 다시 시도해 주세요.'),
        SuggestionBusy: (429,'SUGGESTION_LIMIT','추천이 처리 중이거나 요청 한도에 도달했습니다. 직접 입력하거나 잠시 후 다시 확인해 주세요.'),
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

    @app.exception_handler(OpenAIProviderError)
    async def openai_error(request: Request, exc: OpenAIProviderError):
        messages = {
            'authentication': 'OpenAI API 키를 확인해 주세요.',
            'model_access': 'OpenAI 모델 접근 권한을 확인해 주세요.',
            'quota': 'OpenAI 프로젝트의 결제 및 사용 한도를 확인해 주세요.',
            'rate_limit': 'OpenAI 요청 제한에 도달했습니다. 잠시 후 같은 요청으로 다시 시도해 주세요.',
            'request_schema': 'OpenAI 요청 설정 또는 출력 스키마를 확인해야 합니다.',
            'timeout': 'OpenAI 응답 시간이 초과됐습니다.',
            'network': 'OpenAI 네트워크 연결에 실패했습니다.',
            'server': 'OpenAI 서버 오류가 발생했습니다.',
            'busy': 'AI가 처리 중입니다. 같은 요청으로 다시 시도해 주세요.',
        }
        return JSONResponse(status_code=503, content={'detail': {
            'code': 'STORY_AI_UNAVAILABLE', 'message': messages[exc.reason],
        }}, headers={'Cache-Control': 'no-store'})

    @app.exception_handler(OpenAIOutputError)
    async def openai_output_error(request: Request, exc: OpenAIOutputError):
        messages = {'refusal': 'AI가 이 응답 생성을 거절했습니다.',
                    'incomplete': 'AI 응답이 출력 제한 등으로 완료되지 않았습니다.'}
        return JSONResponse(status_code=502, content={'detail': {
            'code': 'STORY_AI_INVALID_RESPONSE',
            'message': messages.get(exc.reason, 'OpenAI 구조화 응답 검증에 실패했습니다.'),
        }}, headers={'Cache-Control': 'no-store'})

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
