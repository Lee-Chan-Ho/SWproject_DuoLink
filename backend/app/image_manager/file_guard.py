"""Cross-process, reentrant asset-root lock shared by writers and maintenance."""
from contextlib import contextmanager
from functools import wraps
import os
from pathlib import Path
import threading
import time
from app.image_manager.repository import RepositoryError

_states={}
_registry=threading.Lock()


@contextmanager
def asset_guard(directory,*,timeout=20):
    root=Path(directory).resolve();key=os.path.normcase(str(root))
    with _registry:
        lock,local=_states.setdefault(key,(threading.RLock(),threading.local()))
    if not lock.acquire(timeout=timeout):raise RepositoryError('ASSET_MAINTENANCE_BUSY',503)
    stream=None
    try:
        if getattr(local,'depth',0):
            local.depth+=1
            try:yield
            finally:local.depth-=1
            return
        path=root/'.maintenance.lock'
        if path.is_symlink():raise RepositoryError('ASSET_LOCK_PATH_INVALID')
        stream=path.open('a+b');stream.seek(0,2)
        if stream.tell()==0:stream.write(b'0');stream.flush()
        deadline=time.monotonic()+timeout
        while True:
            try:
                stream.seek(0)
                if os.name=='nt':
                    import msvcrt
                    msvcrt.locking(stream.fileno(),msvcrt.LK_NBLCK,1)
                else:
                    import fcntl
                    fcntl.flock(stream.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic()>=deadline:raise RepositoryError('ASSET_MAINTENANCE_BUSY',503)
                time.sleep(.05)
        local.depth=1
        try:yield
        finally:
            local.depth=0;stream.seek(0)
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(stream.fileno(),msvcrt.LK_UNLCK,1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(),fcntl.LOCK_UN)
    finally:
        if stream:stream.close()
        lock.release()


def locked_assets(method):
    @wraps(method)
    def wrapped(self,*args,**kwargs):
        with asset_guard(self.directory):return method(self,*args,**kwargs)
    return wrapped
