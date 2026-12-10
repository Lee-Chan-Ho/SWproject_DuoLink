"""Product composition of the real game and media factories, without ASGI mounts."""
from contextlib import AsyncExitStack, asynccontextmanager
import os
from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.routing import APIRoute
from starlette.routing import Route, compile_path

from app.auth_bootstrap import configured_verifier
from app.game_bootstrap import create_app as create_game_app
from app.media_bootstrap import create_app as create_media_app
from app.server_settings import media_settings_from_environment
from app.config import get_database_path
from app.validation_runtime import validate_app_paths

GAME_STATE = (
    'scenarios',
    'game_store',
    'story_processor',
    'firebase_game_accounts',
    'final_suggestions',
)
MEDIA_STATE = ('repository', 'session_verifier', 'generation_queue', 'assets', 'composer',
               'reviews', 'asset_queries', 'admin_queries', 'uploads', 'voice', 'signup_gateway', 'firebase_gateway',
               'final_scene_generation')


class GameCors:
    """Keep B's CORS policy scoped to its original routes. A remains same-origin."""
    def __init__(self, app, *, patterns, options):
        self.app = app
        self.patterns = patterns
        self.cors = CORSMiddleware(app, **options)

    async def __call__(self, scope, receive, send):
        selected = scope['type'] == 'http' and any(p.fullmatch(scope['path']) for p in self.patterns)
        await (self.cors if selected else self.app)(scope, receive, send)


def create_app(database_path=None, scenario_path=None, *, story_mode=None, provider=None,
               media_settings=None, session_verifier=None, allow_development_voice=False, enable_final_api=None,
               firebase_game_accounts=None):
    database_path = Path(database_path).expanduser().resolve() if database_path is not None else get_database_path()
    media_settings = media_settings or media_settings_from_environment()
    validate_app_paths(database_path, media_settings)
    verifier = configured_verifier(media_settings, session_verifier)
    if firebase_game_accounts is None:
        firebase_game_accounts = os.getenv('DUOLINK_FIREBASE_GAME_ACCOUNTS') == '1'
    if firebase_game_accounts and verifier is None and not media_settings.firebase_project_id:
        raise ValueError('Firebase game accounts require Firebase authentication')
    if (database_path == media_settings.database_path.resolve() or
        (database_path.exists() and media_settings.database_path.exists() and database_path.samefile(media_settings.database_path))):
        raise ValueError('Game and media databases must be separate')
    game = create_game_app(database_path, scenario_path,
                           story_mode=story_mode, provider=provider,enable_final_api=enable_final_api,
                           firebase_game_accounts=firebase_game_accounts)
    media = create_media_app(media_settings, session_verifier=verifier,
                             allow_development_voice=allow_development_voice)
    # FastAPI 0.165 retains included routers lazily; keep them, excluding only
    # the four automatic Starlette documentation routes. No private FastAPI API.
    business_routes = lambda source: [r for r in source.routes if not (isinstance(r, Route) and not isinstance(r, APIRoute))]
    game_routes, media_routes = business_routes(game), business_routes(media)
    keys = lambda source: {(method.upper(), path) for path, methods in source.openapi()['paths'].items() for method in methods if method in {'get','post','put','patch','delete','options','head'}}
    game_keys, media_keys = keys(game), keys(media)
    if game_keys & media_keys:
        raise ValueError('Game/media route collision')
    if set(GAME_STATE) & set(MEDIA_STATE):
        raise ValueError('Game/media state collision')

    @asynccontextmanager
    async def lifespan(application):
        application.state.lifecycle_events = events = []
        application.state.ready = False

        @asynccontextmanager
        async def module(source, name):
            events.append(name + ':starting')
            try:
                async with source.router.lifespan_context(application):
                    events.append(name + ':ready')
                    yield
            finally:
                events.append(name + ':exited')

        try:
            async with AsyncExitStack() as stack:
                await stack.enter_async_context(module(game, 'game'))
                await stack.enter_async_context(module(media, 'media'))
                application.state.ready = True
                yield
        finally:
            application.state.ready = False
            for key in GAME_STATE + MEDIA_STATE:
                if hasattr(application.state, key):
                    delattr(application.state, key)
            events.append('root:closed')

    app = FastAPI(title='DuoLink Game and Media API', version='0.2.0', lifespan=lifespan)
    for routes in (game_routes, media_routes):
        router = APIRouter()
        router.routes.extend(routes)
        app.include_router(router)

    patterns = [compile_path(path)[0] for _, path in sorted(game_keys)]
    media_patterns = [compile_path(path)[0] for _, path in sorted(media_keys)]
    # Reuse the original handlers, selecting by the real route inventory. This also
    # prevents B's SQLite handler from changing an unhandled media exception format.
    def scoped_handler():
        async def handle(request, error):
            path = request.scope['path']
            source = media if any(p.fullmatch(path) for p in media_patterns) else game
            handler = next((source.exception_handlers[k] for k in type(error).__mro__
                            if k in source.exception_handlers), None)
            if handler is None:
                raise error
            return await handler(request, error)
        return handle

    for error_type in game.exception_handlers.keys() | media.exception_handlers.keys():
        app.add_exception_handler(error_type, scoped_handler())
    # Reuse both original cache dispatch functions, with the original CORS options
    # applied only to game routes rather than widening browser access to media.
    cors = next(m for m in game.user_middleware if m.cls is CORSMiddleware)
    app.add_middleware(GameCors, patterns=patterns, options=cors.kwargs)
    caches = [m for source in (game, media) for m in source.user_middleware if m.cls is not CORSMiddleware]
    for middleware in reversed(caches):
        app.add_middleware(middleware.cls, *middleware.args, **middleware.kwargs)
    return app


app = create_app()
