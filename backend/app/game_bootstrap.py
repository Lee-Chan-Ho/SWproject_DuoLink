from contextlib import asynccontextmanager
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.errors import install_error_handlers
from app.api.health import router as health_router
from app.api.sessions import account_router, router as sessions_router
from app.config import get_cors_origins, get_database_path, get_scenario_path, get_story_mode, get_ollama_settings
from app.database.store import GameStore
from app.services.scenario_loader import ScenarioRegistry
from app.services.ollama_provider import OllamaProvider
from app.services.story_turn import StoryTurnProcessor
from app.services.mock_turn import MockTurnProcessor
from app.services.director_turn import DirectorTurnProcessor


def create_app(database_path: str | Path | None = None, scenario_path: str | Path | None = None, *, story_mode: str | None = None, provider=None, enable_final_api=None, firebase_game_accounts=False) -> FastAPI:
    if enable_final_api is None:
        raw=os.getenv('DUOLINK_FINAL_API','0')
        if raw not in {'0','1'}:raise ValueError('DUOLINK_FINAL_API must be 0 or 1')
        enable_final_api=raw=='1'
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.firebase_game_accounts = firebase_game_accounts
        app.state.scenarios = ScenarioRegistry(Path(scenario_path) if scenario_path is not None else get_scenario_path())
        app.state.game_store = GameStore(database_path if database_path is not None else get_database_path())
        mode = story_mode if story_mode is not None else get_story_mode()
        if mode not in {'mock', 'ollama', 'director'}:
            raise ValueError('invalid story mode')
        processor = DirectorTurnProcessor if mode == 'director' else StoryTurnProcessor
        selected = provider
        if mode != 'mock' and selected is None:
            source = os.getenv('DUOLINK_STORY_PROVIDER', 'ollama').strip().lower()
            if source == 'openai':
                from app.services.openai_provider import OpenAIStoryProvider
                selected = OpenAIStoryProvider(os.getenv('OPENAI_API_KEY', '').strip(),
                                               model=os.getenv('DUOLINK_OPENAI_MODEL', 'gpt-4.1-mini').strip(),
                                               timeout=float(os.getenv('DUOLINK_OPENAI_TIMEOUT', '18')))
            elif source == 'ollama':
                selected = OllamaProvider(**get_ollama_settings())
            else:
                raise ValueError('DUOLINK_STORY_PROVIDER must be ollama or openai')
        app.state.story_processor = processor(selected) if mode != 'mock' else MockTurnProcessor()
        yield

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
        if firebase_game_accounts:
            app.include_router(account_voice_router, prefix='/api')
    return app
