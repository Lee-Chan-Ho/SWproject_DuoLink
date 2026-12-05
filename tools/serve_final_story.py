"""Explicit local final-story server. All mutable paths belong to one runtime."""
from pathlib import Path
import argparse,os,sys
p=argparse.ArgumentParser();p.add_argument('--runtime',type=Path,required=True);p.add_argument('--port',type=int,default=8000)
p.add_argument('--story-artwork',action='store_true',help='Enable shared Firestore artwork with explicit server environment')
p.add_argument('--local-voice',action='store_true',help='Enable the isolated local Qwen voice engine')
p.add_argument('--mock-story',action='store_true',help='Run a local UI preview without Ollama inference')
p.add_argument('--ollama-model',default='qwen3.5:9b',help='Use an existing local model')
a=p.parse_args()
root=a.runtime.expanduser().resolve();source=Path(__file__).resolve().parents[1]
if root==source or source.is_relative_to(root) or root.is_relative_to(source):p.error('runtime must be separate from product source')
root.mkdir(parents=True,exist_ok=True)
sys.path.insert(0,str(source/'backend'))
from app.validation_runtime import runtime_environment,sqlite_audit_guard
settings=runtime_environment(root);temp=root/'temp';temp.mkdir(exist_ok=True)
settings.update(DUOLINK_FINAL_API='1',DUOLINK_STORY_MODE='mock' if a.mock_story else 'director',DUOLINK_OLLAMA_MODEL=a.ollama_model,DUOLINK_OLLAMA_CONTEXT='4096',DUOLINK_OLLAMA_TIMEOUT='60',TEMP=str(temp),TMP=str(temp))
if a.story_artwork:
    names=('DUOLINK_STORY_ARTWORK_KEY','DUOLINK_STORY_ARTWORK_PROJECT')
    if not all(os.getenv(name) for name in names):
        p.error('Set both DUOLINK_STORY_ARTWORK_KEY and DUOLINK_STORY_ARTWORK_PROJECT')
    settings.update({name:os.environ[name] for name in names})
if a.local_voice:
    names=('DUOLINK_FINAL_VOICE_PYTHON','DUOLINK_FINAL_VOICE_MODEL')
    if not all(os.getenv(name) for name in names):
        p.error('Set both DUOLINK_FINAL_VOICE_PYTHON and DUOLINK_FINAL_VOICE_MODEL')
    settings.update({name:os.environ[name] for name in names})
os.environ.clear();os.environ.update(settings);sys.dont_write_bytecode=True;sys.addaudithook(sqlite_audit_guard(root))
# Constructing a provider does not load/infer a GPU model. Actual game turns do.
from serve_api import build_server
build_server('127.0.0.1',a.port).run()
