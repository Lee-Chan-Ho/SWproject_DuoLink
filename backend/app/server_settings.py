"""Product composition settings. Values come from the process, never an auto-loaded .env."""
from dataclasses import replace
import os
from pathlib import Path

from app.media_bootstrap import Settings

BACKEND = Path(__file__).resolve().parents[1]


def media_settings_from_environment() -> Settings:
    settings = Settings.from_environment()
    if os.getenv('DUOLINK_FIREBASE_AUTH') == '1' and not settings.firebase_project_id:
        raise ValueError('DUOLINK_FIREBASE_PROJECT_ID is required when Firebase auth is enabled')
    model = os.getenv('DUOLINK_MEDIA_OLLAMA_MODEL', 'gemma4:26b').strip()
    if not model:
        raise ValueError('DUOLINK_MEDIA_OLLAMA_MODEL must not be empty')
    database = Path(os.getenv('DUOLINK_DATABASE_PATH', str(BACKEND/'storage/media.sqlite'))).expanduser().resolve()
    assets = Path(os.environ['DUOLINK_ASSET_DIRECTORY']).expanduser().resolve() if os.getenv('DUOLINK_ASSET_DIRECTORY') else database.parent/'assets'
    return replace(settings, database_path=database, asset_directory=assets, ollama_model=model)