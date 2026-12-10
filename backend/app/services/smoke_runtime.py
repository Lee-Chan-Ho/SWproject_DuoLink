"""Closed media settings for standalone smoke tools, independent of product defaults."""
from pathlib import Path
import tempfile
from uuid import uuid4
from app.main import create_app as product_app
from app.media_bootstrap import Settings

def create_app(database_path, *, story_mode=None, provider=None):
    game = Path(database_path).resolve()
    media = Settings(game.with_name(game.stem+'-media.sqlite3'),
                     asset_directory=game.parent/(game.stem+'-assets'),
                     voice_directory=game.parent/(game.stem+'-voice'))
    return product_app(game, story_mode=story_mode, provider=provider, media_settings=media)

def output_path(name):
    return Path(tempfile.gettempdir())/'duolink-smoke-reports'/uuid4().hex/name
