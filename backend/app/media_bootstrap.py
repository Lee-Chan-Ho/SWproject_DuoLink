"""Internal role-A foundation. Public game/auth routes remain owned by B."""
from __future__ import annotations

import logging
import os
import secrets
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from sqlite3 import Error as DatabaseError
from threading import Event, Thread

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, FileResponse
from pydantic import ValidationError

from app.image_manager.repository import MediaRepository, RepositoryError
from app.media_api.schemas import CommitEvent, PrepareRequest, RegisterScope
from app.dev_ollama import BridgeError, OllamaBridge, Responder, create_router
from app.image_manager.compose import AssetStore, SceneComposer
from app.image_manager.generation_models import ComposeRequest, CancelGeneration
from app.image_manager.workflow_registry import WorkflowRegistry, WorkflowError
from app.workers.generation_store import GenerationQueue
from app.media_api.reviews import ReviewDecision, ReviewService,RegenerationRequest
from app.media_api.assets import AssetQueries
from app.image_manager.storage import S3Storage,StorageConfig,StorageError
from app.image_manager.recovery import RecoveryService
from app.workers.upload import UploadStore
from app.media_api.access import MediaAccess,SessionVerifier
from app.media_api.admin import AdminQueries

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Settings:
    database_path: Path
    internal_token: str | None = None
    journal_mode: str = "DELETE"
    dev_ollama: bool = False
    ollama_model: str = "gemma4:26b"
    generation_enabled: bool = False
    asset_directory: Path | None = None
    reviewer_token: str | None = None
    reviewer_id: str = 'local_quality_reviewer'
    storage_config: StorageConfig | None = None
    firebase_project_id: str | None = None
    voice_enabled: bool = False
    voice_engine_configured: bool = False
    voice_directory: Path | None = None
    firebase_signup_policy: str | None = None
    final_comfy_models: Path | None = None

    def __post_init__(self):
        if self.reviewer_token and self.internal_token and secrets.compare_digest(self.reviewer_token.encode(),self.internal_token.encode()):
            raise ValueError('Review and internal service credentials must be separate')
        if self.final_comfy_models is not None and not self.generation_enabled:
            raise ValueError('Final-scene generation requires the media generation worker')

    @classmethod
    def from_environment(cls) -> Settings:
        return cls(
            database_path=Path(os.getenv("DUOLINK_DATABASE_PATH", "storage/media.sqlite")),
            internal_token=os.getenv("DUOLINK_INTERNAL_TOKEN") or None,
            journal_mode=os.getenv("DUOLINK_SQLITE_JOURNAL", "DELETE"),
            dev_ollama=os.getenv("DUOLINK_DEV_OLLAMA") == "1",
            ollama_model=os.getenv("DUOLINK_OLLAMA_MODEL", "gemma4:26b"),
            generation_enabled=os.getenv('DUOLINK_GENERATION')=='1',
            asset_directory=Path(os.environ['DUOLINK_ASSET_DIRECTORY']) if os.getenv('DUOLINK_ASSET_DIRECTORY') else None,
            reviewer_token=os.getenv('DUOLINK_REVIEW_TOKEN') or None,
            reviewer_id=os.getenv('DUOLINK_REVIEWER_ID','local_quality_reviewer'),
            storage_config=StorageConfig.from_environment() if os.getenv('DUOLINK_STORAGE')=='s3' else None,
            firebase_project_id=os.getenv('DUOLINK_FIREBASE_PROJECT_ID') if os.getenv('DUOLINK_FIREBASE_AUTH')=='1' else None,
            voice_enabled=os.getenv('DUOLINK_VOICE')=='1',
            voice_engine_configured=os.getenv('DUOLINK_VOICE_ENGINE_CONFIGURED')=='1',
            firebase_signup_policy=os.getenv('DUOLINK_FIREBASE_SIGNUP_POLICY') or None,
            final_comfy_models=Path(os.environ['DUOLINK_FINAL_COMFY_MODELS']) if os.getenv('DUOLINK_FINAL_COMFY_MODELS') else None,
            voice_directory=Path(os.environ['DUOLINK_VOICE_DIRECTORY']) if os.getenv('DUOLINK_VOICE_DIRECTORY') else None,
        )


def start_final_worker(state, model_directory, cleanup):
    from app.workers.comfy_client import ComfyClient, ModelVerifier
    from app.workers.generation import GenerationWorker

    registry = state.composer.registry
    client = ComfyClient(verifier=ModelVerifier(model_directory, registry.root/'experiments/model-lock.json',
                                               registry.model_lock_sha256))
    worker = GenerationWorker(state.generation_queue, registry, state.assets, client)
    stop = Event()

    def run():
        try:
            while not stop.is_set():
                try:
                    worker.step()
                except (DatabaseError, OSError, RepositoryError):
                    logger.exception('Final-scene generation worker error')
                stop.wait(1)
        finally:
            client.close()

    thread = Thread(target=run, name='duolink-scene-generation', daemon=True)
    thread.start()

    def shutdown():
        stop.set()
        thread.join(timeout=2)

    cleanup.callback(shutdown)


def create_app(settings: Settings | None = None, *, ollama_responder: Responder | None = None, session_verifier:SessionVerifier|None=None, allow_development_voice:bool=False) -> FastAPI:
    settings = settings or Settings.from_environment()
    from app.media_api.firebase_signup import POLICY_VERSION, signup_router
    if settings.firebase_signup_policy is not None and settings.firebase_signup_policy != POLICY_VERSION:
        raise ValueError('Unrecognized Firebase signup policy version')
    bridge = OllamaBridge(settings.ollama_model, ollama_responder) if settings.dev_ollama else None

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        async with AsyncExitStack() as cleanup:
            if bridge:
                cleanup.push_async_callback(bridge.close)
            application.state.repository = MediaRepository(settings.database_path, journal_mode=settings.journal_mode)
            application.state.assets = AssetStore(application.state.repository, settings.asset_directory or settings.database_path.parent/'assets')
            application.state.session_verifier=session_verifier
            application.state.signup_gateway = None
            application.state.firebase_gateway = None
            if settings.voice_enabled:
                from app.voice.repository import VoiceRepository
                application.state.voice=VoiceRepository(application.state.repository, settings.voice_directory or settings.database_path.parent/'voice')
            if settings.firebase_project_id and session_verifier is None:
                from app.media_api.firebase_gateway import FirebaseGateway
                firebase=FirebaseGateway(settings.firebase_project_id,application.state.repository)
                cleanup.callback(firebase.close)
                application.state.session_verifier=firebase.verifier
                application.state.firebase_gateway = firebase
                if settings.firebase_signup_policy == POLICY_VERSION:
                    application.state.signup_gateway = firebase
            application.state.generation_queue = GenerationQueue(application.state.repository)
            application.state.reviews = ReviewService(application.state.repository, application.state.assets, application.state.generation_queue)
            application.state.admin_queries = AdminQueries(application.state.repository)
            recovery = None
            if settings.generation_enabled:
                application.state.composer = SceneComposer(application.state.repository, WorkflowRegistry(), application.state.assets)
            application.state.final_scene_generation = settings.final_comfy_models is not None
            if settings.final_comfy_models is not None:
                start_final_worker(application.state, settings.final_comfy_models, cleanup)
            if settings.storage_config:
                storage = S3Storage(settings.storage_config)
                cleanup.callback(storage.close)
                application.state.uploads = UploadStore(application.state.repository, application.state.assets, prefix=settings.storage_config.prefix)
                recovery = RecoveryService(application.state.uploads, storage)
            application.state.asset_queries = AssetQueries(application.state.repository, application.state.assets, recovery)
            yield

    app = FastAPI(title="DUOLINK A media foundation", version="0.1.0", lifespan=lifespan)

    app.include_router(signup_router)

    @app.middleware('http')
    async def private_browser_cache(request:Request,call_next):
        if request.url.path == '/api/auth/signup' and request.method == 'POST':
            try: size = int(request.headers.get('content-length', '-1'))
            except ValueError: size = -1
            if not 1 <= size <= 1024:
                return JSONResponse(status_code=413, content={'code':'SIGNUP_REQUEST_BYTES_LIMIT'}, headers={'Cache-Control':'private, no-store'})
        response=await call_next(request)
        if request.url.path=='/api/assets' or request.url.path.startswith(('/api/assets/','/api/admin/media/','/api/auth/','/api/media-review/','/api/voice/')):
            response.headers['Cache-Control']='private, no-store'
            previous=response.headers.get('Vary','')
            response.headers['Vary']=(previous+', ' if previous else '')+'Cookie, Authorization'
        return response

    @app.exception_handler(StorageError)
    async def storage_error(_request: Request,error: StorageError):
        return JSONResponse(status_code=503,content={'code':'STORAGE_UNAVAILABLE','message':'자산 저장소 연결을 확인하고 다시 시도하세요.',
            'retryable':error.retryable,'request_id':None,'details':[]},headers={'Cache-Control':'no-store'})

    @app.exception_handler(BridgeError)
    async def bridge_error(_request: Request, error: BridgeError):
        return JSONResponse(status_code=error.status, content={
            "code": error.code, "message": "로컬 AI 연결 상태를 확인하세요.",
            "retryable": error.status in (429, 503), "request_id": None, "details": [],
        }, headers={"Cache-Control": "no-store"})

    @app.exception_handler(RepositoryError)
    async def domain_error(_request: Request, error: RepositoryError):
        return JSONResponse(status_code=error.status, content={
            "code": error.code, "message": "요청 조건이나 접근 권한을 확인하세요.",
            "retryable": error.code in ("HEAD_REVISION_CONFLICT", "RECONCILIATION_REQUIRED", "GENERATION_QUEUE_FULL", "ASSET_MAINTENANCE_BUSY"),
            "request_id": None, "details": [],
        }, headers={"Cache-Control": "no-store"})

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, _error: RequestValidationError):
        return JSONResponse(status_code=422, content={
            "code": "INVALID_REQUEST", "message": "요청 형식이 올바르지 않습니다.",
            "retryable": False, "request_id": None, "details": [],
        }, headers={"Cache-Control": "no-store"})

    def internal_access(request: Request):
        if not settings.internal_token:
            raise RepositoryError("INTERNAL_AUTH_NOT_CONFIGURED", 503)
        authorization = request.headers.get("authorization", "")
        if request.headers.get("origin") is not None:
            raise RepositoryError("INTERNAL_BROWSER_REQUEST_FORBIDDEN", 403)
        supplied = authorization.removeprefix("Bearer ") if authorization.startswith("Bearer ") else ""
        if not supplied or not secrets.compare_digest(supplied.encode(), settings.internal_token.encode()):
            raise RepositoryError("UNAUTHORIZED", 401)

    def repository(request: Request) -> MediaRepository:
        return request.app.state.repository

    @app.get("/health")
    def health():
        return {"status": "ok", "service": "duolink-media-a", "stage": "foundation"}

    router = APIRouter(prefix="/api/internal/media", dependencies=[Depends(internal_access)])

    @router.post("/scopes", status_code=201)
    def register_scope(body: RegisterScope, store: MediaRepository = Depends(repository)):
        return store.register_scope(body)

    @router.post("/candidates", status_code=201)
    def prepare(body: PrepareRequest, store: MediaRepository = Depends(repository)):
        return store.prepare(body)

    @router.post("/commits")
    def commit(body: CommitEvent, request: Request, store: MediaRepository = Depends(repository)):
        receipt=store.receive_commit(body)
        if settings.generation_enabled and receipt.status=='APPLIED':
            # The B commit remains durable even on backpressure; retrying the same event enrolls without duplicates.
            request.app.state.generation_queue.synchronize(context_id=body.context_id)
        return receipt

    @router.get("/contexts/{context_id}/head")
    def head(context_id: str, store: MediaRepository = Depends(repository)):
        return store.get_head(context_id)

    def asset_services(request: Request):
        return request.app.state

    def generation_services(request: Request):
        if not settings.generation_enabled: raise RepositoryError('GENERATION_NOT_ENABLED',503)
        return request.app.state

    @router.post('/compose',status_code=201)
    def compose(body: ComposeRequest, services=Depends(generation_services)):
        try: return services.composer.prepare(body)
        except (WorkflowError,ValidationError) as error: raise RepositoryError('GENERATION_CONFIGURATION_INVALID',422) from error

    @router.get('/jobs/{job_id}')
    def generation_status(job_id: str, owner_scope: str, owner_epoch: int, services=Depends(generation_services)):
        row=services.generation_queue.get(job_id,owner_scope,owner_epoch)
        with services.repository.connection() as connection:
            ids=[item[0] for item in connection.execute('SELECT asset_id FROM media_assets WHERE job_id=?',(job_id,))]
        return {'job_id':job_id,'context_id':row['context_id'],'status':'CANCELLED' if row['intent_status']=='CANCELLED' else row['status'],
            'asset_ids':ids,'last_error':row['last_error'],'cancel_version':row['cancel_version']}

    @router.post('/jobs/{job_id}/cancel')
    def cancel_generation(job_id: str, body: CancelGeneration, services=Depends(generation_services)):
        row=services.generation_queue.cancel(job_id,body.owner_scope,body.owner_epoch)
        return {'job_id':job_id,'status':row['status'],'cancel_version':row['cancel_version']}

    @router.get('/assets')
    def asset_list(owner_scope:str,owner_epoch:int,after:str|None=None,services=Depends(asset_services)):
        return services.asset_queries.list(owner_scope,owner_epoch,after=after)

    @router.get('/assets/{asset_id}')
    def asset_info(asset_id:str,owner_scope:str,owner_epoch:int,services=Depends(asset_services)):
        return services.asset_queries.info(asset_id,owner_scope,owner_epoch)

    @router.get('/assets/{asset_id}/content')
    def asset_content(asset_id:str,owner_scope:str,owner_epoch:int,services=Depends(asset_services)):
        return FileResponse(services.asset_queries.content(asset_id,owner_scope,owner_epoch),media_type='image/png',filename=asset_id+'.png',headers={'Cache-Control':'no-store'})

    app.include_router(router)
    async def browser_actor(request:Request):
        return await MediaAccess(request.app.state.repository,request.app.state.session_verifier).session(request)

    async def admin_actor(request:Request):
        return await MediaAccess(request.app.state.repository,request.app.state.session_verifier).session(request,capability='media:admin')

    from app.voice.api import voice_router
    from app.voice.body_limit import VoiceBodyLimit
    app.add_middleware(VoiceBodyLimit)
    # DEVELOPMENT_CONFIRMED is never B message/ownership verification.
    # Only a validation factory may explicitly enable its synthetic synthesis flow.
    app.include_router(voice_router(browser_actor, enabled=settings.voice_enabled,
        engine_configured=settings.voice_engine_configured and allow_development_voice))

    @app.get('/api/auth/session')
    def browser_session(actor=Depends(browser_actor)):
        role='ADMIN' if 'media:admin' in actor.capabilities else 'REVIEWER' if 'media:review' in actor.capabilities else 'USER'
        return {'uid':actor.principal_id,'role':role,'expires_at':actor.expires_at}

    @app.get('/api/auth/updates')
    def updates_status(request: Request, actor=Depends(browser_actor)):
        gateway = request.app.state.firebase_gateway
        if gateway is None: raise RepositoryError('FIREBASE_UNAVAILABLE', 503)
        return {'subscribed': gateway.updates_subscription(actor.principal_id)}

    @app.delete('/api/auth/updates')
    def stop_updates(request: Request, actor=Depends(browser_actor)):
        origin = f"{request.url.scheme}://{request.headers.get('host', '')}"
        if request.headers.get('origin') != origin or request.headers.get('sec-fetch-site') in ('cross-site', 'same-site'):
            raise RepositoryError('UPDATES_ORIGIN_FORBIDDEN', 403)
        gateway = request.app.state.firebase_gateway
        if gateway is None: raise RepositoryError('FIREBASE_UNAVAILABLE', 503)
        gateway.remove_updates_subscription(actor.principal_id)
        return {'subscribed': False}

    async def browser_reviewer(request:Request):
        actor=await MediaAccess(request.app.state.repository,request.app.state.session_verifier).session(request,capability='media:review')
        if request.method!='GET':
            origin=request.url.scheme+'://'+request.headers.get('host','')
            if request.headers.get('origin')!=origin or request.headers.get('sec-fetch-site') in ('cross-site','same-site'):
                raise RepositoryError('REVIEW_ORIGIN_FORBIDDEN',403)
        return actor

    @app.get('/api/media-review/pending')
    def verified_pending(actor=Depends(browser_reviewer),services=Depends(asset_services)):return services.reviews.pending()

    @app.get('/api/media-review/assets/{asset_id}/content')
    def verified_review_image(asset_id:str,actor=Depends(browser_reviewer),services=Depends(asset_services)):
        return FileResponse(services.reviews.original(asset_id,actor.principal_id),media_type='image/png',headers={'Cache-Control':'no-store'})

    @app.post('/api/media-review/decisions')
    def verified_decision(body:ReviewDecision,actor=Depends(browser_reviewer),services=Depends(generation_services)):
        if body.action!='QUALITY':raise RepositoryError('REVIEW_ACTION_FORBIDDEN',403)
        return services.reviews.decide(body,actor.principal_id)

    @app.post('/api/media-review/regeneration')
    def verified_regeneration(body:RegenerationRequest,actor=Depends(browser_reviewer),services=Depends(generation_services)):
        return services.reviews.request_regeneration(body,actor.principal_id)

    @app.get('/api/assets')
    def browser_assets(after:str|None=None,limit:int=30,actor=Depends(browser_actor),services=Depends(asset_services)):
        return services.asset_queries.list(actor.owner_scope,actor.owner_epoch,after=after,limit=limit)

    @app.get('/api/assets/scene-catalog')
    def browser_scene_catalog(style_id:str,after:str|None=None,limit:int=100,actor=Depends(browser_actor),services=Depends(asset_services)):
        page=services.asset_queries.list(actor.owner_scope,actor.owner_epoch,after=after,limit=limit,style_id=style_id,scene_projection=True)
        return {**page,'principal_id':actor.principal_id,'auth_epoch':actor.auth_epoch,'style_id':style_id}

    @app.get('/api/assets/{asset_id}')
    def browser_asset(asset_id:str,actor=Depends(browser_actor),services=Depends(asset_services)):
        return services.asset_queries.info(asset_id,actor.owner_scope,actor.owner_epoch)

    @app.get('/api/assets/{asset_id}/content')
    def browser_content(asset_id:str,expected_version:int|None=None,actor=Depends(browser_actor),services=Depends(asset_services)):
        return FileResponse(services.asset_queries.content(asset_id,actor.owner_scope,actor.owner_epoch,expected_version=expected_version),media_type='image/png',headers={'Cache-Control':'no-store'})

    @app.get('/api/admin/media/assets')
    def admin_assets(purpose:str|None=None,quality:str|None=None,lifecycle:str|None=None,query:str='',after:str='',limit:int=30,
        actor=Depends(admin_actor),services=Depends(asset_services)):
        return services.admin_queries.list(purpose=purpose,quality=quality,lifecycle=lifecycle,query=query,after=after,limit=limit)

    @app.get('/api/admin/media/audit')
    def admin_audit(after:int=0,limit:int=30,actor=Depends(admin_actor),services=Depends(asset_services)):
        return services.admin_queries.audit(after=after,limit=limit)

    @app.get('/api/admin/media/assets/{asset_id}/content')
    def admin_original(asset_id:str,actor=Depends(admin_actor),services=Depends(asset_services)):
        return FileResponse(services.reviews.original(asset_id,actor.principal_id),media_type='image/png',headers={'Cache-Control':'no-store'})

    def reviewer_access(request: Request):
        if not settings.reviewer_token or not settings.generation_enabled: raise RepositoryError('REVIEW_NOT_CONFIGURED',503)
        if request.headers.get('origin') is not None: raise RepositoryError('REVIEW_BROWSER_REQUEST_FORBIDDEN',403)
        authorization=request.headers.get('authorization','')
        supplied=authorization.removeprefix('Bearer ') if authorization.startswith('Bearer ') else ''
        if not supplied or not secrets.compare_digest(supplied.encode(),settings.reviewer_token.encode()): raise RepositoryError('REVIEWER_UNAUTHORIZED',401)
    review_router=APIRouter(prefix='/api/internal/media/reviews',dependencies=[Depends(reviewer_access)])
    @review_router.post('')
    def review_asset(body: ReviewDecision, request: Request):
        return request.app.state.reviews.decide(body,settings.reviewer_id)
    @review_router.get('/pending')
    def pending_reviews(request: Request): return request.app.state.reviews.pending()
    @review_router.get('/assets/{asset_id}/content')
    def review_original(asset_id: str, request: Request):
        path=request.app.state.reviews.original(asset_id,settings.reviewer_id)
        return FileResponse(path,media_type='image/png',filename=asset_id+'.png',headers={'Cache-Control':'no-store'})
    app.include_router(review_router)
    if bridge:
        app.include_router(create_router(bridge))
    return app
