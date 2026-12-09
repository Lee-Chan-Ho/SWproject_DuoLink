"""Opt-in Qwen synthesis for a local final-story installation."""
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
from subprocess import TimeoutExpired
from tempfile import TemporaryDirectory
from threading import Lock

from fastapi import HTTPException

from app.image_manager.repository import RepositoryError
from app.voice.audio import normalize_reference
from app.voice.engine import IsolatedQwenEngine


_worker = Lock()
_logger = logging.getLogger(__name__)


def _configured_engine(adapter: Path | None) -> IsolatedQwenEngine | None:
    python = os.getenv('DUOLINK_FINAL_VOICE_PYTHON')
    model = os.getenv('DUOLINK_FINAL_VOICE_MODEL')
    if python and model:
        runner = Path(__file__).resolve().parents[3] / 'voice-engine' / 'qwen_runner.py'
        try:
            return IsolatedQwenEngine(Path(python), runner, Path(model), adapter=adapter)
        except (OSError, ValueError):
            pass
    return None


def configured_voice() -> IsolatedQwenEngine | None:
    adapter = os.getenv('DUOLINK_FINAL_VOICE_ADAPTER')
    return _configured_engine(Path(adapter) if adapter else None)


@dataclass(frozen=True)
class HeroineVoice:
    engine: IsolatedQwenEngine
    reference: Path
    transcript: str


def configured_heroine() -> HeroineVoice | None:
    path = os.getenv('DUOLINK_FINAL_HEROINE_PROFILE')
    if not path:
        return None
    try:
        profile_path = Path(path).resolve(strict=True)
        profile = json.loads(profile_path.read_text(encoding='utf-8'))
        engine = _configured_engine(profile_path.parent / profile['adapter'])
        reference = (profile_path.parent / profile['reference']).resolve(strict=True)
        transcript = profile['reference_text']
        if engine is not None and reference.is_file() and isinstance(transcript, str) and transcript.strip():
            return HeroineVoice(engine, reference, transcript)
    except (OSError, ValueError, TypeError, KeyError):
        return None
    return None


def synthesize_heroine(profile: HeroineVoice, text: str) -> bytes:
    if not _worker.acquire(blocking=False):
        raise voice_error(429, '다른 음성을 만들고 있어요. 잠시 뒤에 다시 시도해 주세요.')
    try:
        return profile.engine.synthesize(profile.reference, profile.transcript, text, timeout=60).wav
    except TimeoutExpired as error:
        _logger.warning('Heroine voice synthesis timed out')
        raise voice_error(504, '한서윤 V2 음성 생성 시간이 초과됐어요. 잠시 뒤 다시 시도해 주세요.') from error
    except (OSError, RuntimeError, ValueError) as error:
        _logger.warning('Heroine voice synthesis failed (%s)', type(error).__name__)
        raise voice_error(503, '로컬 서버에서 한서윤 V2 음성을 만들지 못했어요.') from error
    finally:
        _worker.release()


def voice_error(status: int, message: str) -> HTTPException:
    return HTTPException(status, detail={'code': 'FINAL_VOICE', 'message': message})


def capture_first_greeting(directory: Path, line: str, wav: bytes):
    """Save the same bytes sent to the local game as a candidate for review."""
    digest = sha256(wav).hexdigest()
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    filename = 'first-greeting.wav'
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=directory, prefix='.pending-') as staging:
        draft = Path(staging)
        (draft / filename).write_bytes(wav)
        manifest = {'clips': [{'file': filename, 'text': line, 'sha256': digest}]}
        (draft / 'inventory.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
        draft.rename(directory / f'{stamp}-{digest[:12]}')


def synthesize_voice(engine: IsolatedQwenEngine, recording: bytes, transcript: str, text: str) -> bytes:
    if not _worker.acquire(blocking=False):
        raise voice_error(429, '다른 음성을 만들고 있어요. 잠시 뒤에 다시 시도해 주세요.')
    try:
        wav = normalize_reference(recording).wav
        with TemporaryDirectory(prefix='duolink-final-reference-') as directory:
            reference = Path(directory) / 'reference.wav'
            reference.write_bytes(wav)
            return engine.synthesize(reference, transcript, text, timeout=60).wav
    except RepositoryError as error:
        raise voice_error(422, '녹음이 너무 작거나 길이가 맞지 않습니다. 조용한 곳에서 5~60초 분량으로 다시 녹음해 주세요.') from error
    except (OSError, RuntimeError, ValueError, TimeoutExpired) as error:
        raise voice_error(503, '로컬 음성 합성에 실패했어요. 잠시 뒤 다시 시도해 주세요.') from error
    finally:
        _worker.release()
