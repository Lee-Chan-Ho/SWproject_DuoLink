"""Explicit local operator console. Separate from B auth and the public game server."""
import secrets
import time
from pathlib import Path

from fastapi import FastAPI,Request,Depends
from fastapi.responses import JSONResponse,FileResponse,HTMLResponse
from app.image_manager.repository import RepositoryError
from app.media_api.reviews import ReviewDecision,RegenerationRequest


class OperatorSession:
    def __init__(self,*,clock=time.time):
        self.clock=clock;self.grant=secrets.token_urlsafe(32);self.grant_expires=clock()+300
        self.cookie=None;self.csrf=None;self.expires=0

    def exchange(self,grant):
        if not self.grant or self.clock()>=self.grant_expires or not secrets.compare_digest(grant,self.grant):raise RepositoryError('LOCAL_GRANT_INVALID',401)
        self.grant=None;self.cookie=secrets.token_urlsafe(32);self.csrf=secrets.token_urlsafe(32);self.expires=self.clock()+3600

    def verify(self,cookie,csrf=None,*,mutation=False):
        if not cookie or not self.cookie or self.clock()>=self.expires or not secrets.compare_digest(cookie,self.cookie):raise RepositoryError('LOCAL_SESSION_REQUIRED',401)
        if mutation and (not csrf or not secrets.compare_digest(csrf,self.csrf)):raise RepositoryError('CSRF_REQUIRED',403)


def create_review_console(service,dist:Path,*,port=8766,session=None):
    session=session or OperatorSession();app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    origin=f'http://127.0.0.1:{port}';dist=Path(dist).resolve()

    @app.middleware('http')
    async def local_only(request:Request,call_next):
        if request.headers.get('host')!=f'127.0.0.1:{port}' or request.client.host not in ('127.0.0.1','::1','testclient'):
            return JSONResponse({'code':'LOOPBACK_REQUIRED'},403)
        if request.headers.get('origin') not in (None,origin) or request.headers.get('sec-fetch-site') in ('cross-site','same-site'):
            return JSONResponse({'code':'LOCAL_ORIGIN_REQUIRED'},403)
        response=await call_next(request)
        response.headers.update({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer',
            'Content-Security-Policy':"default-src 'self'; img-src 'self' blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'"})
        return response

    @app.exception_handler(RepositoryError)
    async def error(_request,error):return JSONResponse({'code':error.code,'message':'검토 권한 또는 자산 상태를 확인하세요.'},error.status)

    def access(request:Request):
        session.verify(request.cookies.get('duolink_operator'),request.headers.get('x-review-csrf'),mutation=request.method!='GET')

    @app.post('/api/reviewer/session')
    async def bootstrap(request:Request):
        if request.headers.get('origin')!=origin:raise RepositoryError('LOCAL_ORIGIN_REQUIRED',403)
        try:body=await request.json()
        except ValueError:raise RepositoryError('INVALID_REQUEST',422)
        grant=body.get('grant') if isinstance(body,dict) else None
        if not isinstance(grant,str) or len(grant)>128:raise RepositoryError('LOCAL_GRANT_INVALID',401)
        session.exchange(grant)
        response=JSONResponse({'csrf':session.csrf,'mode':'LOCAL_OPERATOR'})
        response.set_cookie('duolink_operator',session.cookie,httponly=True,samesite='strict',max_age=3600,path='/api/reviewer')
        return response

    @app.get('/api/reviewer/session',dependencies=[Depends(access)])
    def current():return {'csrf':session.csrf,'mode':'LOCAL_OPERATOR'}

    @app.delete('/api/reviewer/session',dependencies=[Depends(access)])
    def logout():
        session.cookie=None;session.csrf=None
        response=JSONResponse({'status':'SIGNED_OUT'});response.delete_cookie('duolink_operator',path='/api/reviewer');return response

    @app.get('/api/reviewer/pending',dependencies=[Depends(access)])
    def pending():return service.pending()

    @app.get('/api/reviewer/assets/{asset_id}/content',dependencies=[Depends(access)])
    def original(asset_id:str):return FileResponse(service.original(asset_id,'local_quality_reviewer'),media_type='image/png')

    @app.post('/api/reviewer/decisions',dependencies=[Depends(access)])
    def decide(body:ReviewDecision):return service.decide(body,'local_quality_reviewer')

    @app.post('/api/reviewer/regeneration',dependencies=[Depends(access)])
    def regenerate(body:RegenerationRequest):return service.request_regeneration(body,'local_quality_reviewer')

    @app.get('/review')
    def page():return HTMLResponse((dist/'index.html').read_text(encoding='utf-8').replace('<head>','<head><meta name="duolink-console" content="local-operator">'))

    @app.get('/assets/{name:path}')
    def asset(name:str):
        path=(dist/'assets'/name).resolve()
        if not path.is_relative_to(dist/'assets') or not path.is_file():raise RepositoryError('FILE_NOT_FOUND',404)
        return FileResponse(path)
    return app,session
