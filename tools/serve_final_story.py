"""Explicit local final-story server. All mutable paths belong to one runtime."""
from pathlib import Path
import argparse,os,sys
p=argparse.ArgumentParser();p.add_argument('--runtime',type=Path,required=True);p.add_argument('--port',type=int,default=8000)
p.add_argument('--story-provider',choices=['ollama','openai'],default=os.getenv('DUOLINK_STORY_PROVIDER','ollama'))
p.add_argument('--debug-turns',action='store_true',help='Write redacted turn traces inside this isolated runtime')
a=p.parse_args()
if not 1<=a.port<=65535:p.error('port outside 1..65535')
root=a.runtime.expanduser().resolve();source=Path(__file__).resolve().parents[1]
if root==source or source.is_relative_to(root) or root.is_relative_to(source):p.error('runtime must be separate from product source')
root.mkdir(parents=True,exist_ok=True)
sys.path.insert(0,str(source/'backend'))
from app.validation_runtime import runtime_environment,sqlite_audit_guard
from app.services.openai_provider import OPENAI_ENV,OpenAIProvider,OpenAIConfigurationError
openai_env={key:os.environ[key] for key in OPENAI_ENV if key in os.environ} if a.story_provider=='openai' else {}
if a.story_provider=='openai':
    try:OpenAIProvider()
    except OpenAIConfigurationError as exc:p.error(str(exc))
settings=runtime_environment(root);temp=root/'temp';temp.mkdir(exist_ok=True)
settings.update(DUOLINK_FINAL_API='1',DUOLINK_STORY_MODE='director',DUOLINK_OLLAMA_MODEL='qwen3.5:9b',DUOLINK_OLLAMA_CONTEXT='4096',DUOLINK_OLLAMA_TIMEOUT='60',TEMP=str(temp),TMP=str(temp))
settings.pop('OPENAI_API_KEY',None)
settings.update(openai_env)
settings['DUOLINK_STORY_PROVIDER']=a.story_provider
settings['DUOLINK_SUGGESTIONS']='1' if a.story_provider=='openai' else '0'
settings['DUOLINK_MODERATION']=openai_env.get('DUOLINK_MODERATION','1') if a.story_provider=='openai' else '0'
settings['DUOLINK_FINAL_DEBUG']='1' if a.debug_turns else '0'
settings['DUOLINK_NARRATION']='1'
os.environ.clear();os.environ.update(settings);sys.dont_write_bytecode=True;sys.addaudithook(sqlite_audit_guard(root))
# Constructing a provider does not load/infer a GPU model. Actual game turns do.
from serve_api import build_server
import logging
logging.basicConfig(level=logging.WARNING,format='%(asctime)s %(levelname)s %(name)s %(message)s')
logging.getLogger('app.services.openai_provider').setLevel(logging.INFO)
logging.getLogger('app.services.final_suggestions').setLevel(logging.INFO)
logging.getLogger('app.services.final_safety').setLevel(logging.INFO)
build_server('127.0.0.1',a.port).run()
