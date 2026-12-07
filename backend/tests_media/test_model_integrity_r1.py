"""Deterministic 8-byte integrity tests; no real model or GPU."""
import hashlib
import json
import os
from pathlib import Path
import pytest
from app.workers.comfy_client import ModelVerifier, ComfyError

GRAPH={'1':{'class_type':'VAELoader','inputs':{'vae_name':'ae.safetensors'}}}

def setup(tmp_path):
    root=tmp_path/'models';(root/'vae').mkdir(parents=True)
    model=root/'vae/ae.safetensors';model.write_bytes(b'original')
    lock=tmp_path/'lock.json';raw=json.dumps({'vae/ae.safetensors':{'bytes':8,'sha256':hashlib.sha256(b'original').hexdigest()}}).encode();lock.write_bytes(raw)
    return model,lock,ModelVerifier(root,lock,hashlib.sha256(raw).hexdigest())

def test_normal_model(tmp_path):
    _,_,verifier=setup(tmp_path)
    assert verifier.verify(GRAPH)=={'vae/ae.safetensors':hashlib.sha256(b'original').hexdigest()}

@pytest.mark.parametrize('change,code',[('missing','NOT_PINNED_OR_MISSING'),('size','BYTES_MISMATCH'),('same_size','HASH_MISMATCH'),('same_size_mtime','HASH_MISMATCH'),('replacement','HASH_MISMATCH')])
def test_changed_model_never_trusted_by_metadata(tmp_path,change,code):
    model,_,verifier=setup(tmp_path);verifier.verify(GRAPH);before=model.stat()
    if change=='missing':model.unlink()
    elif change=='size':model.write_bytes(b'changed-size')
    elif change=='replacement':
        other=model.with_name('replacement');other.write_bytes(b'changed!');os.utime(other,ns=(before.st_atime_ns,before.st_mtime_ns));os.replace(other,model)
    else:
        model.write_bytes(b'changed!')
        if change=='same_size_mtime':
            os.utime(model,ns=(before.st_atime_ns,before.st_mtime_ns))
            assert model.stat().st_size==before.st_size and model.stat().st_mtime_ns==before.st_mtime_ns
    with pytest.raises(ComfyError,match=code):verifier.verify(GRAPH)

@pytest.mark.parametrize('when',['before_construction','after_first_verify'])
def test_lock_tampering_is_rejected(tmp_path,when):
    model,lock,verifier=setup(tmp_path);digest=hashlib.sha256(lock.read_bytes()).hexdigest()
    if when=='after_first_verify':verifier.verify(GRAPH)
    lock.write_bytes(b'{}')
    with pytest.raises(ComfyError,match='LOCK_MISMATCH'):
        if when=='before_construction':ModelVerifier(model.parent.parent,lock,digest)
        else:verifier.verify(GRAPH)

class Wrapped:
    def __init__(self,stream,change,after_close=False):self.stream=stream;self.change=change;self.changed=False;self.after_close=after_close
    def __enter__(self):self.stream.__enter__();return self
    def __exit__(self,*args):
        result=self.stream.__exit__(*args)
        if self.after_close:self.change()
        return result
    def fileno(self):return self.stream.fileno()
    def read(self,n):
        data=self.stream.read(n)
        if not self.changed and not self.after_close:self.changed=True;self.change()
        return data


def test_mutation_during_hash_is_detected(tmp_path,monkeypatch):
    model,_,verifier=setup(tmp_path);before=model.stat();original=Path.open
    def change():
        with original(model,'wb') as stream:stream.write(b'changed!')
        os.utime(model,ns=(before.st_atime_ns,before.st_mtime_ns+1_000_000_000))
    def wrapped(path,*args,**kwargs):
        stream=original(path,*args,**kwargs)
        return Wrapped(stream,change) if path==model and args==('rb',) else stream
    monkeypatch.setattr(Path,'open',wrapped)
    with pytest.raises(ComfyError,match='HASH_MISMATCH'):verifier.verify(GRAPH)


def test_same_content_file_replacement_during_hash_is_detected(tmp_path,monkeypatch):
    model,_,verifier=setup(tmp_path);before=model.stat();other=model.with_name('replacement');other.write_bytes(b'original');os.utime(other,ns=(before.st_atime_ns,before.st_mtime_ns));original=Path.open
    def wrapped(path,*args,**kwargs):
        stream=original(path,*args,**kwargs)
        return Wrapped(stream,lambda:os.replace(other,model),after_close=True) if path==model and args==('rb',) else stream
    monkeypatch.setattr(Path,'open',wrapped)
    with pytest.raises(ComfyError,match='HASH_MISMATCH'):verifier.verify(GRAPH)


def test_root_escape_policy_is_preserved(tmp_path):
    root=tmp_path/'models';(root/'vae').mkdir(parents=True);outside=tmp_path/'outside';outside.write_bytes(b'original');key='vae/../../outside';lock=tmp_path/'lock';raw=json.dumps({key:{'bytes':8,'sha256':hashlib.sha256(b'original').hexdigest()}}).encode();lock.write_bytes(raw)
    graph={'1':{'class_type':'VAELoader','inputs':{'vae_name':'../../outside'}}}
    with pytest.raises(ComfyError,match='NOT_PINNED_OR_MISSING'):ModelVerifier(root,lock,hashlib.sha256(raw).hexdigest()).verify(graph)


def test_path_and_handle_ctime_representations_are_compared_consistently(tmp_path,monkeypatch):
    from types import SimpleNamespace
    model,_,verifier=setup(tmp_path);inode=model.stat().st_ino;original=os.fstat
    def handle_stat(fd):
        stat=original(fd)
        if stat.st_ino!=inode:return stat
        return SimpleNamespace(st_dev=stat.st_dev,st_ino=stat.st_ino,st_size=stat.st_size,
                               st_mtime_ns=stat.st_mtime_ns,st_ctime_ns=stat.st_ctime_ns+10_000_000)
    monkeypatch.setattr(os,'fstat',handle_stat)
    assert verifier.verify(GRAPH)['vae/ae.safetensors']==hashlib.sha256(b'original').hexdigest()
    before=model.stat();model.write_bytes(b'changed!');os.utime(model,ns=(before.st_atime_ns,before.st_mtime_ns))
    with pytest.raises(ComfyError,match='HASH_MISMATCH'):verifier.verify(GRAPH)
