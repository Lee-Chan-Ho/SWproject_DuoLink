"""Every direct pytest run uses a private runtime before app collection."""
import os
import sys
import tempfile
import pytest
from app.validation_runtime import runtime_environment, sqlite_audit_guard

@pytest.hookimpl(trylast=True)
def pytest_sessionstart(session):
    root = session.config._tmp_path_factory.getbasetemp()
    env = runtime_environment(root)
    os.environ.clear()
    os.environ.update(env)
    (root/'temp').mkdir(exist_ok=True)
    os.environ['TEMP'] = os.environ['TMP'] = str(root/'temp')
    tempfile.tempdir = None
    sys.addaudithook(sqlite_audit_guard(root))
