"""Explicit local final-story server. All mutable paths belong to one runtime."""
from pathlib import Path
import argparse,os,sys
p=argparse.ArgumentParser();p.add_argument('--runtime',type=Path,required=True);p.add_argument('--port',type=int,default=8000);a=p.parse_args()
root=a.runtime.expanduser().resolve();source=Path(__file__).resolve().parents[1]
if root==source or source.is_relative_to(root) or root.is_relative_to(source):p.error('runtime must be separate from product source')
root.mkdir(parents=True,exist_ok=True)
sys.path.insert(0,str(source/'backend'))
from app.validation_runtime import runtime_environment,sqlite_audit_guard
settings=runtime_environment(root);temp=root/'temp';temp.mkdir(exist_ok=True)
settings.update(DUOLINK_FINAL_API='1',DUOLINK_STORY_MODE='director',DUOLINK_OLLAMA_MODEL='qwen3.5:9b',DUOLINK_OLLAMA_CONTEXT='4096',DUOLINK_OLLAMA_TIMEOUT='60',TEMP=str(temp),TMP=str(temp))
os.environ.clear();os.environ.update(settings);sys.dont_write_bytecode=True;sys.addaudithook(sqlite_audit_guard(root))
# Constructing a provider does not load/infer a GPU model. Actual game turns do.
from serve_api import build_server
build_server('127.0.0.1',a.port).run()
