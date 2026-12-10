from contextlib import asynccontextmanager
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.errors import install_error_handlers
from app.api.health import router as health_router
from app.api.sessions import account_router, router as sessions_router
from app.config import get_cors_origins, get_database_path, get_scenario_path, get_story_mode
from app.database.store import GameStore
from app.services.scenario_loader import ScenarioRegistry
from app.services.openai_provider import create_story_provider
from app.services.story_turn import StoryTurnProcessor
from app.services.mock_turn import MockTurnProcessor
from app.services.director_turn import DirectorTurnProcessor


def create_app(
    database_path: str | Path | None = None,
    scenario_path: str | Path | None = None,
    *,
    story_mode: str | None = None,
    provider=None,
    enable_final_api=None,
    firebase_game_accounts=False,
) -> FastAPI:
    if enable_final_api is None:
        raw=os.getenv('DUOLINK_FINAL_API','0')
        if raw not in {'0','1'}:raise ValueError('DUOLINK_FINAL_API must be 0 or 1')
        enable_final_api=raw=='1'
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.firebase_game_accounts = firebase_game_accounts
        app.state.scenarios = ScenarioRegistry(
            Path(scenario_path)
            if scenario_path is not None
            else get_scenario_path()
        )
        app.state.game_store = GameStore(
            database_path
            if database_path is not None
            else get_database_path()
        )
        from app.services.final_suggestions import SuggestionService

        try:
            app.state.final_suggestions = SuggestionService()
            mode = (
                story_mode
                if story_mode is not None
                else get_story_mode()
            )
            if mode not in {'mock', 'ollama', 'director'}:
                raise ValueError('invalid story mode')
            processor = (
                DirectorTurnProcessor
                if mode == 'director'
                else StoryTurnProcessor
            )
            app.state.story_processor = (
                processor(
                    provider if provider is not None
                    else create_story_provider()
                )
                if mode != 'mock'
                else MockTurnProcessor()
            )
            yield
        finally:
            if hasattr(app.state, 'final_suggestions'):
                delattr(app.state, 'final_suggestions')

    app = FastAPI(title='DuoLink Backend', version='0.1.0', lifespan=lifespan,
                  description='Stage 8: versioned scenarios, local Story AI, opt-in Game Director and dialogue quality.')
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_cors_origins(),
        allow_credentials=False,
        allow_methods=['GET', 'POST'],
        allow_headers=['Content-Type', 'Authorization'],
    )

    @app.middleware('http')
    async def no_cache_session_data(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith('/api/sessions'):
            response.headers['Cache-Control'] = 'no-store'
        return response

    install_error_handlers(app)
    app.include_router(health_router, prefix='/api')
    app.include_router(sessions_router, prefix='/api')
    if firebase_game_accounts:
        if not enable_final_api:
            raise ValueError('Firebase game accounts require the final story API')
        app.include_router(account_router, prefix='/api')
    if enable_final_api:
        from app.api.final_sessions import account_voice_router, router as final_router
        app.include_router(final_router,prefix='/api')
        recommendations=os.getenv('DUOLINK_SUGGESTIONS','0')
        if recommendations not in {'0','1'}:raise ValueError('DUOLINK_SUGGESTIONS must be 0 or 1')
        if recommendations=='1':
            from app.api.final_sessions import suggestion_router
            app.include_router(suggestion_router,prefix='/api')
        narration=os.getenv('DUOLINK_NARRATION','0')
        if narration not in {'0','1'}:raise ValueError('DUOLINK_NARRATION must be 0 or 1')
        if narration=='1':
            from app.api.final_sessions import narration_router
            app.include_router(narration_router,prefix='/api')
        if firebase_game_accounts:
            app.include_router(account_voice_router, prefix='/api')
    return app
