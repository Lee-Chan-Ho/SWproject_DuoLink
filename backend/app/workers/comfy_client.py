from __future__ import annotations
import hashlib
import json
import os
import re
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit
import httpx


class ComfyError(Exception):
    def __init__(self, code, *, rejected=False):
        self.code,self.rejected=code,rejected
        super().__init__(code)


class ModelVerifier:
    def __init__(self, model_root: Path, lock_path: Path, expected_lock_digest: str):
        raw=Path(lock_path).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=expected_lock_digest: raise ComfyError('MODEL_LOCK_MISMATCH',rejected=True)
        self.root=Path(model_root).resolve(); self.lock=json.loads(raw)
        self.lock_path=Path(lock_path); self.lock_digest=expected_lock_digest
        # Diagnostic metadata only. No fingerprint ever skips content hashing.
        self.cache={}

    @staticmethod
    def _identity(stat):
        return (stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns)

    def verify(self, graph):
        if hashlib.sha256(self.lock_path.read_bytes()).hexdigest()!=self.lock_digest:
            raise ComfyError('MODEL_LOCK_MISMATCH',rejected=True)
        required={'UNETLoader':('diffusion_models','unet_name'),'CLIPLoader':('text_encoders','clip_name'),
            'VAELoader':('vae','vae_name'),'LoadBackgroundRemovalModel':('background_removal','bg_removal_name')}
        evidence={}
        for node in graph.values():
            if node['class_type'] not in required: continue
            folder,key=required[node['class_type']]; relative=folder+'/'+node['inputs'][key]
            expected=self.lock.get(relative); path=(self.root/relative).resolve()
            if not expected or not path.is_relative_to(self.root) or not path.is_file(): raise ComfyError('MODEL_NOT_PINNED_OR_MISSING',rejected=True)
            stat=path.stat()
            if stat.st_size!=expected['bytes']: raise ComfyError('MODEL_BYTES_MISMATCH',rejected=True)
            identity=self._identity(stat)
            sha=hashlib.sha256()
            try:
                with path.open('rb') as stream:
                    opened=self._identity(os.fstat(stream.fileno()))
                    # Windows path/descriptor ctime representations may differ.
                    # Compare ctime within the same API, never use it to skip SHA.
                    if opened[:4]!=identity[:4]:
                        raise ComfyError('MODEL_HASH_MISMATCH',rejected=True)
                    while block:=stream.read(8*1024**2): sha.update(block)
                    after=self._identity(os.fstat(stream.fileno()))
                named=self._identity(path.stat())
            except OSError as error:
                raise ComfyError('MODEL_HASH_MISMATCH',rejected=True) from error
            if after!=opened or named!=identity or sha.hexdigest()!=expected['sha256']:
                raise ComfyError('MODEL_HASH_MISMATCH',rejected=True)
            self.cache[relative]=identity
            evidence[relative]=expected['sha256']
        return evidence


class ComfyClient:
    def __init__(self, base_url='http://127.0.0.1:8188', *, verifier: ModelVerifier, client=None, minimum_free_bytes=5*1024**3):
        url=urlsplit(base_url)
        if url.scheme!='http' or url.hostname not in ('127.0.0.1','localhost','::1') or url.username or url.password or url.path not in ('','/') or url.query or url.fragment:
            raise ValueError('Comfy endpoint must be a loopback HTTP origin')
        self.http=client or httpx.Client(base_url=base_url.rstrip('/'),timeout=20,follow_redirects=False,trust_env=False)
        self.verifier=verifier; self.model_evidence={}
        self.minimum_free_bytes=minimum_free_bytes

    def _json(self, path, *, body=None):
        try:
            response=self.http.get(path) if body is None else self.http.post(path,json=body)
            if response.status_code>=400:
                raise ComfyError('COMFY_REQUEST_REJECTED' if response.status_code<500 else 'COMFY_SERVER_ERROR',rejected=body is not None and 400<=response.status_code<500)
            if 300<=response.status_code<400: raise ComfyError('COMFY_REDIRECT_REFUSED')
            value=response.json()
            if not isinstance(value,dict): raise ComfyError('COMFY_RESPONSE_SHAPE')
            return value
        except (httpx.HTTPError,ValueError) as error: raise ComfyError('COMFY_CONNECTION_UNKNOWN') from error

    def queue(self): return self._json('/queue')
    def preflight(self, graph):
        stats=self._json('/system_stats')
        devices=stats.get('devices',[])
        # Comfy's vram_free already includes its unused allocator cache. Add only
        # its active allocations, so resident models do not look like another game's VRAM.
        if not any(device.get('type')=='cuda' and min(device.get('vram_total',0),device.get('vram_free',0)+
            max(0,device.get('torch_vram_total',0)-device.get('torch_vram_free',0)))>=self.minimum_free_bytes for device in devices):
            raise ComfyError('GPU_MEMORY_BUSY')
        self.model_evidence=self.verifier.verify(graph)
        info=self._json('/object_info')
        for node in graph.values():
            description=info.get(node['class_type'])
            if not description: raise ComfyError('COMFY_NODE_MISSING',rejected=True)
            required=description.get('input',{}).get('required',{})
            for name,value in node['inputs'].items():
                rule=required.get(name)
                if rule and isinstance(rule[0],list) and not isinstance(value,list) and value not in rule[0]:
                    raise ComfyError('COMFY_ENUM_INPUT_UNAVAILABLE',rejected=True)

    def upload(self, reference, data):
        if hashlib.sha256(data).hexdigest()!=reference.sha256: raise ComfyError('REFERENCE_CONTENT_CHANGED',rejected=True)
        try:
            response=self.http.post('/upload/image',files={'image':(reference.filename,data,'image/png')},data={'type':'input','overwrite':'false'})
            response.raise_for_status(); result=response.json()
        except (httpx.HTTPError,ValueError) as error: raise ComfyError('REFERENCE_UPLOAD_FAILED') from error
        if result.get('name')!=reference.filename or result.get('subfolder','')!='' or result.get('type')!='input':
            raise ComfyError('REFERENCE_UPLOAD_NAME_MISMATCH',rejected=True)

    def submit(self, payload):
        result=self._json('/prompt',body=payload)
        if result.get('prompt_id')!=payload['prompt_id']: raise ComfyError('SUBMISSION_ID_UNCONFIRMED')
        return result

    @staticmethod
    def _ours(item, attempt):
        return (isinstance(item,list) and len(item)>3 and item[1]==attempt['prompt_id']
            and isinstance(item[3],dict) and item[3].get('duolink_attempt_id')==attempt['attempt_id']
            and item[3].get('duolink_graph_sha256')==attempt['graph_hash'])

    def lookup(self, attempt):
        history=self._json('/history/'+attempt['prompt_id'])
        entry=history.get(attempt['prompt_id'])
        if entry:
            if not self._ours(entry.get('prompt'),attempt): raise ComfyError('PROMPT_IDENTITY_CONFLICT')
            if entry.get('status',{}).get('completed') or entry.get('status',{}).get('status_str')=='error': return 'HISTORY',entry
        queue=self.queue()
        for field in ('queue_running','queue_pending'):
            for item in queue.get(field,[]):
                if isinstance(item,list) and len(item)>1 and item[1]==attempt['prompt_id']:
                    if not self._ours(item,attempt): raise ComfyError('PROMPT_IDENTITY_CONFLICT')
                    return 'RUNNING' if field=='queue_running' else 'QUEUED',None
        return 'ABSENT',None

    def download(self, image):
        filename=image.get('filename',''); folder=image.get('subfolder','')
        # SaveImage returns Windows separators on Windows. Normalize before the
        # same absolute-path/traversal checks; never accept a drive or UNC path.
        folder=folder.replace('\\','/')
        if (not re.fullmatch(r'[A-Za-z0-9_.-]{1,255}',filename) or filename in ('.','..')
            or image.get('type','output')!='output' or PurePosixPath(folder).is_absolute()
            or not re.fullmatch(r'[A-Za-z0-9_./-]*',folder)
            or any(part in ('.','..') for part in folder.split('/') if part)):
            raise ComfyError('INVALID_OUTPUT_DESCRIPTOR',rejected=True)
        try:
            with self.http.stream('GET','/view',params={'filename':filename,'subfolder':folder,'type':'output'}) as response:
                response.raise_for_status(); data=bytearray()
                for block in response.iter_bytes():
                    data.extend(block)
                    if len(data)>32*1024*1024: raise ComfyError('OUTPUT_BYTES_LIMIT',rejected=True)
                return bytes(data)
        except httpx.HTTPError as error: raise ComfyError('OUTPUT_DOWNLOAD_FAILED') from error

    def close(self): self.http.close()
