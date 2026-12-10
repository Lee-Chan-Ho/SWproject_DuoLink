"""Explicit local final-story server. All mutable paths belong to one runtime."""
from pathlib import Path
import argparse
import os
import sys

p = argparse.ArgumentParser()
p.add_argument('--runtime', type=Path, required=True)
p.add_argument('--port', type=int, default=8000)
p.add_argument('--story-provider', choices=('ollama', 'openai'), default=None)
p.add_argument('--debug-turns', action='store_true', help='Write private turn traces inside this runtime')
p.add_argument('--story-artwork', action='store_true', help='Enable shared Firestore artwork explicitly')
p.add_argument('--comfy-models', type=Path, help='Enable private final-scene generation through local ComfyUI on port 8188')
p.add_argument('--local-voice', action='store_true', help='Enable explicitly configured local final-story voices')
p.add_argument('--voice-pack', type=Path, help='Read a locally approved authored voice pack')
p.add_argument('--shared-story-voice', action='store_true', help='Read the published Firestore voice catalog')
p.add_argument('--remote-npc-voice', action='store_true', help='Permit authenticated remote requests for confirmed NPC lines')
p.add_argument('--remote-player-voice', action='store_true', help='Permit authenticated HTTPS player voice synthesis')
p.add_argument('--mock-story', action='store_true', help='Explicit limited UI preview without model inference')
p.add_argument('--ollama-model', default='qwen3.5:9b', help='Use an existing installed local model')
p.add_argument('--openai-key-file', type=Path, help='Read a private server-side key file')
p.add_argument('--openai-model', default=None)
p.add_argument('--firebase-game', action='store_true', help='Require verified Firebase game ownership')
p.add_argument('--signup-policy', choices=('signup-ko-v2',))
a = p.parse_args()
if not 1 <= a.port <= 65535:
    p.error('port outside 1..65535')
if a.signup_policy and not a.firebase_game:
    p.error('--signup-policy requires --firebase-game')
if a.comfy_models is not None and (not a.firebase_game or a.mock_story):
    p.error('--comfy-models requires --firebase-game and the real story mode')
if a.shared_story_voice and not a.firebase_game:
    p.error('--shared-story-voice requires --firebase-game')
if a.remote_npc_voice and not (a.firebase_game and a.local_voice):
    p.error('--remote-npc-voice requires --firebase-game and --local-voice')
if a.remote_player_voice and not (a.firebase_game and a.local_voice):
    p.error('--remote-player-voice requires --firebase-game and --local-voice')
env_provider = os.getenv('DUOLINK_STORY_PROVIDER')
if env_provider is not None and env_provider not in ('ollama', 'openai'):
    p.error('DUOLINK_STORY_PROVIDER must be ollama or openai')
if a.mock_story and (a.openai_key_file is not None or a.story_provider == 'openai' or a.openai_model is not None):
    p.error('--mock-story cannot be combined with explicit OpenAI options')
if a.story_provider == 'ollama' and (a.openai_key_file is not None or a.openai_model is not None):
    p.error('--story-provider ollama cannot be combined with OpenAI options')
provider = a.story_provider or ('openai' if a.openai_key_file is not None else env_provider or 'ollama')
if a.mock_story:
    provider = 'ollama'  # Explicit mock mode never restores inherited OpenAI settings.
if a.openai_model is not None and provider != 'openai':
    p.error('--openai-model requires an OpenAI provider selection')

root = a.runtime.expanduser().resolve()
source = Path(__file__).resolve().parents[1]
local_demo = source / '.local' / 'firebase-final-demo'
if root != local_demo and (root == source or source.is_relative_to(root) or root.is_relative_to(source)):
    p.error('runtime must be separate from product source or use the ignored .local/firebase-final-demo')

sys.dont_write_bytecode = True
sys.path.insert(0, str(source / 'backend'))
from app.validation_runtime import runtime_environment, sqlite_audit_guard
from app.services.openai_provider import (
    OPENAI_ENV, OpenAIProvider, OpenAIConfigurationError, read_openai_key,
)

# Validate effective settings before creating the runtime. Construction makes no API call.
openai_env = {}
if provider == 'openai' and not a.mock_story:
    openai_env = {key: os.environ[key] for key in OPENAI_ENV if key in os.environ}
    if a.openai_key_file is not None:
        try:
            openai_env['OPENAI_API_KEY'] = read_openai_key(a.openai_key_file)
        except ValueError as error:
            p.error(str(error))
    if a.openai_model is not None:
        openai_env['DUOLINK_OPENAI_MODEL'] = a.openai_model
    openai_env.setdefault('DUOLINK_OPENAI_MODEL', 'gpt-6.1-terra')
    openai_env.setdefault('DUOLINK_MODERATION', '1')
    if openai_env['DUOLINK_MODERATION'] not in ('0', '1'):
        p.error('DUOLINK_MODERATION must be 0 or 1')
    # The canonical provider also reads history/effort/token/timeout environment values.
    # Give validation exactly the whitelist that will reach the server, then restore it.
    previous = {key: os.environ.get(key) for key in OPENAI_ENV}
    try:
        for key in OPENAI_ENV:
            os.environ.pop(key, None)
        os.environ.update(openai_env)
        OpenAIProvider(api_key=openai_env.get('OPENAI_API_KEY', ''),
                       model=openai_env['DUOLINK_OPENAI_MODEL'])
    except OpenAIConfigurationError as error:
        p.error(str(error))
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

opt_in = {}
if a.comfy_models is not None:
    models = a.comfy_models.expanduser().resolve()
    required_models = ('diffusion_models/z_image_turbo_bf16.safetensors',
                       'text_encoders/qwen_3_4b.safetensors', 'vae/ae.safetensors')
    if any(not (models / name).is_file() for name in required_models):
        p.error('--comfy-models must contain the pinned Z-Image diffusion model, text encoder and VAE')
    opt_in.update(DUOLINK_GENERATION='1', DUOLINK_FINAL_COMFY_MODELS=str(models))
if a.firebase_game:
    names = ('DUOLINK_FIREBASE_PROJECT_ID', 'GOOGLE_APPLICATION_CREDENTIALS')
    if not all(os.getenv(name) for name in names):
        p.error('Set DUOLINK_FIREBASE_PROJECT_ID and GOOGLE_APPLICATION_CREDENTIALS')
    opt_in.update({name: os.environ[name] for name in names})
    opt_in.update(DUOLINK_FIREBASE_AUTH='1', DUOLINK_FIREBASE_GAME_ACCOUNTS='1')
    if a.signup_policy:
        opt_in['DUOLINK_FIREBASE_SIGNUP_POLICY'] = a.signup_policy
if a.story_artwork:
    names = ('DUOLINK_STORY_ARTWORK_KEY', 'DUOLINK_STORY_ARTWORK_PROJECT')
    if not all(os.getenv(name) for name in names):
        p.error('Set both DUOLINK_STORY_ARTWORK_KEY and DUOLINK_STORY_ARTWORK_PROJECT')
    opt_in.update({name: os.environ[name] for name in names})
if a.voice_pack:
    pack = a.voice_pack.expanduser().resolve()
    if not (pack / 'approved_voice.json').is_file():
        p.error('--voice-pack requires an approved_voice.json manifest')
    opt_in['DUOLINK_STORY_VOICE_PACK'] = str(pack)
elif a.local_voice:
    pack = root / 'voice' / 'approved-heroine'
    if (pack / 'approved_voice.json').is_file():
        opt_in['DUOLINK_STORY_VOICE_PACK'] = str(pack)
if a.shared_story_voice:
    opt_in['DUOLINK_SHARED_STORY_VOICE'] = '1'
if a.remote_npc_voice:
    opt_in['DUOLINK_REMOTE_NPC_VOICE'] = '1'
if a.remote_player_voice:
    opt_in['DUOLINK_REMOTE_PLAYER_VOICE'] = '1'
if a.local_voice:
    opt_in['DUOLINK_FIRST_GREETING_CAPTURE'] = str(root / 'voice' / 'first-greeting-captures')
    local_install = Path('C:/AI/Qwen3-TTS')
    lab = source / '.local' / 'voice-lab'
    voice_assets = {
        'DUOLINK_FINAL_VOICE_PYTHON': local_install / '.venv' / 'Scripts' / 'python.exe',
        'DUOLINK_FINAL_VOICE_MODEL': local_install / 'models' / 'Qwen3-TTS-12Hz-0.6B-Base',
        'DUOLINK_FINAL_VOICE_ADAPTER': lab / 'v1-formal-screen' / 'final-model' / 'adapter.safetensors',
        'DUOLINK_FINAL_HEROINE_PROFILE': lab / 'v2-formal-screen' / 'service-candidate' / 'model.json',
    }
    for name, demo_default in voice_assets.items():
        configured = os.getenv(name)
        if configured:
            path = Path(configured).expanduser().resolve()
        elif root == local_demo and os.name == 'nt':
            path = demo_default.resolve()
        else:
            p.error(f'Set {name} to an existing local voice asset')
        if not (path.is_dir() if name == 'DUOLINK_FINAL_VOICE_MODEL' else path.is_file()):
            p.error(f'Set {name} to an existing local voice asset')
        opt_in[name] = str(path)

settings = runtime_environment(root)
temp = root / 'temp'
temp.mkdir(exist_ok=True)
settings.update(DUOLINK_FINAL_API='1', DUOLINK_STORY_MODE='mock' if a.mock_story else 'director',
                DUOLINK_OLLAMA_MODEL=a.ollama_model, DUOLINK_OLLAMA_CONTEXT='4096',
                DUOLINK_OLLAMA_TIMEOUT='60', TEMP=str(temp), TMP=str(temp))
settings.pop('OPENAI_API_KEY', None)
settings.update(openai_env)
settings.update(opt_in)
settings['DUOLINK_STORY_PROVIDER'] = provider
settings['DUOLINK_SUGGESTIONS'] = '1' if provider == 'openai' and not a.mock_story else '0'
settings['DUOLINK_MODERATION'] = openai_env.get('DUOLINK_MODERATION', '1') if provider == 'openai' and not a.mock_story else '0'
settings['DUOLINK_FINAL_DEBUG'] = '1' if a.debug_turns else '0'
settings['DUOLINK_NARRATION'] = '1'
# Override inherited cache destinations; never create cache output in A/B lab directories.
settings['NUMBA_CACHE_DIR'] = str(root / 'cache' / 'numba')
if a.local_voice:
    settings['HF_HOME'] = str(root / 'cache' / 'huggingface')
    settings['TORCH_HOME'] = str(root / 'cache' / 'torch')
os.environ.clear()
os.environ.update(settings)
sys.dont_write_bytecode = True
sys.addaudithook(sqlite_audit_guard(root))

from serve_api import build_server
import logging
logging.basicConfig(level=logging.WARNING, format='%(asctime)s %(levelname)s %(name)s %(message)s')
logging.getLogger('app.services.openai_provider').setLevel(logging.INFO)
logging.getLogger('app.services.final_suggestions').setLevel(logging.INFO)
logging.getLogger('app.services.final_safety').setLevel(logging.INFO)
build_server('127.0.0.1', a.port).run()
