"""Read-only guard before operator tools open an existing media runtime for writing."""
from pathlib import Path
import sqlite3

def require_media_database(path):
    path=Path(path).expanduser().resolve()
    if not path.is_file(): raise ValueError('Select an existing media database')
    with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as con:
        tables={row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'game_sessions' in tables or not {'scopes','media_assets'} <= tables:
        raise ValueError('Select the separate initialized media database, not a game database')
    return path
