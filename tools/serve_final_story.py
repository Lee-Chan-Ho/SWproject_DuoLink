"""Explicit local final-story server. All mutable paths belong to one runtime."""
from pathlib import Path
import argparse,os,sys
p=argparse.ArgumentParser();p.add_argument('--runtime',type=Path,required=True);p.add_argument('--port',type=int,default=8000)
p.add_argument('--story-artwork',action='store_true',help='Enable shared Firestore artwork with explicit server environment')
p.add_argument('--local-voice',action='store_true',help='Enable the isolated local Qwen voice engine')
p.add_argument('--voice-pack',type=Path,help='Read a locally approved authored voice pack')
p.add_argument('--shared-story-voice',action='store_true',help='Read the published Firestore voice catalog')
p.add_argument('--remote-npc-voice',action='store_true',help='Permit authenticated remote requests for confirmed NPC lines')
p.add_argument('--mock-story',action='store_true',help='Run a local UI preview without Ollama inference')
p.add_argument('--ollama-model',default='qwen3.5:9b',help='Use an existing local model')
p.add_argument('--openai-key-file',type=Path,help='Use OpenAI for story replies, with credentials read from a private file')
p.add_argument('--openai-model',default='gpt-4.1-mini',help='OpenAI model for story replies')
p.add_argument('--firebase-game',action='store_true',help='Require a verified Firebase account for final game sessions')
p.add_argument('--signup-policy', choices=('signup-ko-v2',), help='Enable Firebase signup with the specified consent policy')
a=p.parse_args()
if a.signup_policy and not a.firebase_game:
    p.error('--signup-policy requires --firebase-game')
if a.remote_npc_voice and not (a.firebase_game and a.local_voice):
    p.error('--remote-npc-voice requires --firebase-game and --local-voice')
root=a.runtime.expanduser().resolve();source=Path(__file__).resolve().parents[1]
local_demo = source / '.local' / 'firebase-final-demo'
if root != local_demo and (root == source or source.is_relative_to(root) or root.is_relative_to(source)):
    p.error('runtime must be outside source or use the ignored .local/firebase-final-demo directory')
root.mkdir(parents=True,exist_ok=True)
sys.path.insert(0,str(source/'backend'))
from app.validation_runtime import runtime_environment,sqlite_audit_guard
settings=runtime_environment(root);temp=root/'temp';temp.mkdir(exist_ok=True)
settings.update(DUOLINK_FINAL_API='1',DUOLINK_STORY_MODE='mock' if a.mock_story else 'director',DUOLINK_OLLAMA_MODEL=a.ollama_model,DUOLINK_OLLAMA_CONTEXT='4096',DUOLINK_OLLAMA_TIMEOUT='60',TEMP=str(temp),TMP=str(temp))
if a.openai_key_file:
    from app.services.openai_provider import read_openai_key
    if a.mock_story:
        p.error('--mock-story and --openai-key-file cannot be used together')
    try:
        settings.update(DUOLINK_STORY_PROVIDER='openai', DUOLINK_OPENAI_MODEL=a.openai_model,
                        OPENAI_API_KEY=read_openai_key(a.openai_key_file))
    except ValueError as error:
        p.error(str(error))
if a.firebase_game:
    names=('DUOLINK_FIREBASE_PROJECT_ID','GOOGLE_APPLICATION_CREDENTIALS')
    if not all(os.getenv(name) for name in names):
        p.error('Set DUOLINK_FIREBASE_PROJECT_ID and GOOGLE_APPLICATION_CREDENTIALS')
    settings.update({name:os.environ[name] for name in names})
    settings.update(DUOLINK_FIREBASE_AUTH='1',DUOLINK_FIREBASE_GAME_ACCOUNTS='1')
    if a.signup_policy:
        settings['DUOLINK_FIREBASE_SIGNUP_POLICY'] = a.signup_policy
if a.story_artwork:
    names=('DUOLINK_STORY_ARTWORK_KEY','DUOLINK_STORY_ARTWORK_PROJECT')
    if not all(os.getenv(name) for name in names):
        p.error('Set both DUOLINK_STORY_ARTWORK_KEY and DUOLINK_STORY_ARTWORK_PROJECT')
    settings.update({name:os.environ[name] for name in names})
if a.voice_pack:
    pack=a.voice_pack.expanduser().resolve()
    if not (pack/'approved_voice.json').is_file():
        p.error('--voice-pack requires an approved_voice.json manifest')
    settings['DUOLINK_STORY_VOICE_PACK']=str(pack)
elif a.local_voice:
    approved_pack=root/'voice'/'approved-heroine'
    if (approved_pack/'approved_voice.json').is_file():
        settings['DUOLINK_STORY_VOICE_PACK']=str(approved_pack)
if a.shared_story_voice:
    if not a.firebase_game:
        p.error('--shared-story-voice requires --firebase-game')
    settings['DUOLINK_SHARED_STORY_VOICE']='1'
if a.remote_npc_voice:
    settings['DUOLINK_REMOTE_NPC_VOICE']='1'
if a.local_voice:
    lab=source/'.local'/'voice-lab'
    settings['DUOLINK_FIRST_GREETING_CAPTURE']=str(root/'voice'/'first-greeting-captures')
    voice={
        'DUOLINK_FINAL_VOICE_PYTHON': Path('C:/AI/Qwen3-TTS/.venv/Scripts/python.exe'),
        'DUOLINK_FINAL_VOICE_MODEL': Path('C:/AI/Qwen3-TTS/models/Qwen3-TTS-12Hz-0.6B-Base'),
        'DUOLINK_FINAL_VOICE_ADAPTER': lab/'v1-formal-screen'/'final-model'/'adapter.safetensors',
        'DUOLINK_FINAL_HEROINE_PROFILE': lab/'v2-formal-screen'/'service-candidate'/'model.json',
    }
    for name, default in voice.items():
        path=Path(os.getenv(name) or default).expanduser().resolve()
        if not (path.is_dir() if name == 'DUOLINK_FINAL_VOICE_MODEL' else path.is_file()):
            p.error(f'Set {name} to an existing local voice asset')
        settings[name]=str(path)
    cache=Path(os.getenv('NUMBA_CACHE_DIR') or (lab/'v1-followup-runtime'/'numba')).expanduser().resolve()
    cache.mkdir(parents=True,exist_ok=True)
    settings['NUMBA_CACHE_DIR']=str(cache)
os.environ.clear();os.environ.update(settings);sys.dont_write_bytecode=True;sys.addaudithook(sqlite_audit_guard(root))
# Constructing a provider does not load/infer a GPU model. Actual game turns do.
from serve_api import build_server
build_server('127.0.0.1',a.port).run()
