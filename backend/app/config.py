"""Backend configuration; environment variables take precedence over defaults."""
import os

DEFAULT_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"


def get_cors_origins() -> list[str]:
    raw = os.getenv("DUOLINK_CORS_ORIGINS", DEFAULT_ORIGINS)
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


def get_database_path():
    from pathlib import Path
    default = Path(__file__).resolve().parents[1] / 'data' / 'duolink.sqlite3'
    return Path(os.getenv('DUOLINK_DB_PATH', str(default))).expanduser().resolve()


def get_scenario_path():
    from pathlib import Path
    default = Path(__file__).resolve().parents[2] / 'game_data' / 'scenarios'
    return Path(os.getenv('DUOLINK_SCENARIO_PATH', str(default))).expanduser().resolve()


def get_story_mode():
    mode = os.getenv('DUOLINK_STORY_MODE', 'mock').strip().lower()
    if mode not in {'mock', 'ollama', 'director'}:
        raise ValueError('DUOLINK_STORY_MODE must be mock, ollama or director')
    return mode


def get_ollama_settings():
    model = os.getenv('DUOLINK_OLLAMA_MODEL', 'qwen3.5:9b').strip()
    context = int(os.getenv('DUOLINK_OLLAMA_CONTEXT', '4096'))
    timeout = float(os.getenv('DUOLINK_OLLAMA_TIMEOUT', '60'))
    if not model or not 4096 <= context <= 32768 or not 1 <= timeout <= 180:
        raise ValueError('invalid Ollama settings')
    settings = {'model': model, 'context': context, 'timeout': timeout}
    if os.getenv('DUOLINK_FINAL_VOICE_PYTHON') and os.getenv('DUOLINK_FINAL_VOICE_MODEL'):
        settings['keep_alive'] = 0
    return settings
