"""An existing output is rejected before tests run or evidence is written."""
from pathlib import Path
import hashlib
import os
import subprocess
import sys
import pytest

ROOT=Path(__file__).resolve().parents[2]

def snapshot(path):
    if path.is_file():return {'file':hashlib.sha256(path.read_bytes()).hexdigest()}
    return {p.relative_to(path).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
            for p in path.rglob('*') if p.is_file()}

@pytest.mark.parametrize('kind',['results','empty','file'])
def test_existing_output_is_rejected_without_overwriting(tmp_path,kind):
    output=tmp_path/'existing'
    if kind=='file':output.write_bytes(b'preserve existing non-directory')
    else:
        output.mkdir()
        if kind=='results':
            for name,data in [('summary.json',b'{"previous":"preserve"}'),('tests_game.xml',b'<previous/>'),('tests_game.txt',b'old output')]:
                (output/name).write_bytes(data)
    before=snapshot(output);env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',PYTHONIOENCODING='utf-8')
    result=subprocess.run([sys.executable,str(ROOT/'tools/run_backend_checks.py'),'--output',str(output)],
                          cwd=ROOT,env=env,capture_output=True,text=True)
    assert result.returncode==2 and 'already exists' in result.stderr.lower()
    assert snapshot(output)==before
    if output.is_dir():assert not (output/'r').exists()
