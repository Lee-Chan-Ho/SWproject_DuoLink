"""Opt-in validation runtime boundaries; ordinary product configuration is unchanged."""
import os
from pathlib import Path
from urllib.parse import unquote, urlsplit

PREFIXES = ('DUOLINK_', 'AWS_', 'VITE_', 'GOOGLE_', 'FIREBASE_', 'GCLOUD_', 'OPENAI_')

def runtime_environment(root, parent=None):
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    env = {k:v for k,v in (os.environ if parent is None else parent).items()
           if not k.startswith(PREFIXES) and k not in {'PYTHONPATH','PYTHONHOME','GOOGLE_APPLICATION_CREDENTIALS'}}
    env.update(DUOLINK_VALIDATION_RUNTIME=str(root), DUOLINK_DB_PATH=str(root/'game.sqlite3'),
               DUOLINK_DATABASE_PATH=str(root/'media.sqlite3'), DUOLINK_ASSET_DIRECTORY=str(root/'assets'),
               DUOLINK_VOICE_DIRECTORY=str(root/'voice'), DUOLINK_STORY_MODE='mock',
               DUOLINK_DEV_OLLAMA='0', DUOLINK_GENERATION='0', DUOLINK_FIREBASE_AUTH='0',
               DUOLINK_VOICE='0', DUOLINK_VOICE_ENGINE_CONFIGURED='0', DUOLINK_STORAGE='local',
               PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8', AWS_EC2_METADATA_DISABLED='true')
    return env

def require_within(path, root):
    path = Path(path).expanduser().resolve()
    if not path.is_relative_to(Path(root).resolve()):
        raise ValueError('Validation path escapes isolated runtime')
    return path

def validate_app_paths(game, media):
    root = os.getenv('DUOLINK_VALIDATION_RUNTIME')
    if root:
        for path in (game, media.database_path,
                     media.asset_directory or media.database_path.parent/'assets',
                     media.voice_directory or media.database_path.parent/'voice'):
            require_within(path, root)

def sqlite_audit_guard(root):
    # Installed only inside pytest, before collection. It survives environment
    # clearing by test fixtures; it cannot be disabled by deleting DUOLINK_ vars.
    root = Path(root).resolve()
    def audit(event, args):
        if event != 'sqlite3.connect':
            return
        value = os.fsdecode(args[0])
        if value == ':memory:':
            return
        if value.startswith('file:'):
            parsed = urlsplit(value)
            if parsed.netloc not in ('', 'localhost'):
                raise ValueError('Validation SQLite URI authority is not local')
            value = unquote(parsed.path)
            if os.name == 'nt' and len(value)>2 and value[0]=='/' and value[2]==':':
                value = value[1:]
        require_within(value, root)
    return audit
