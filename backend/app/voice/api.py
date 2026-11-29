"""Opt-in authenticated private voice routes. No implicit uploads or model execution."""
from fastapi import APIRouter,Depends,Request
from fastapi.responses import Response
from app.image_manager.repository import RepositoryError
from app.voice.models import RegisterVoice,SynthesizeVoice,DeleteVoice,CancelVoiceRequest


def voice_router(browser_actor,*,enabled=False,engine_configured=False):
    router=APIRouter(prefix='/api/voice')

    def store(request:Request):
        if not enabled:raise RepositoryError('VOICE_SERVER_NOT_ENABLED',503)
        return request.app.state.voice

    async def actor(request:Request):
        verified=await browser_actor(request)
        if request.method!='GET':
            origin=request.url.scheme+'://'+request.headers.get('host','')
            if request.headers.get('origin')!=origin or request.headers.get('sec-fetch-site') in ('cross-site','same-site'):
                raise RepositoryError('VOICE_ORIGIN_FORBIDDEN',403)
        return verified

    @router.get('/profile')
    def current(owner=Depends(actor),repository=Depends(store)):
        return {**repository.status(owner),'engine_configured':engine_configured,'engine_verified':False,'mode':'DEVELOPMENT_CONFIRMED'}

    @router.post('/profile',status_code=201)
    def register(body:RegisterVoice,owner=Depends(actor),repository=Depends(store)):
        return repository.register(owner,body)

    @router.post('/profiles/{profile_id}/delete')
    def delete(profile_id:str,body:DeleteVoice,owner=Depends(actor),repository=Depends(store)):
        return repository.delete(owner,profile_id,body.expected_version)

    @router.post('/synthesis',status_code=202)
    def synthesize(body:SynthesizeVoice,owner=Depends(actor),repository=Depends(store)):
        if not engine_configured:raise RepositoryError('VOICE_ENGINE_NOT_CONFIGURED',503)
        return repository.enqueue(owner,body)

    @router.get('/jobs/{job_id}')
    def job(job_id:str,owner=Depends(actor),repository=Depends(store)):return repository.job(owner,job_id)

    @router.post('/requests/cancel')
    def cancel_request(body:CancelVoiceRequest,owner=Depends(actor),repository=Depends(store)):
        return repository.cancel_request(owner,body.request_id)

    @router.post('/jobs/{job_id}/cancel')
    def cancel(job_id:str,owner=Depends(actor),repository=Depends(store)):return repository.cancel(owner,job_id)

    @router.get('/jobs/{job_id}/content')
    def content(job_id:str,owner=Depends(actor),repository=Depends(store)):
        return Response(repository.result(owner,job_id),media_type='audio/wav',headers={'Cache-Control':'private, no-store'})

    return router
