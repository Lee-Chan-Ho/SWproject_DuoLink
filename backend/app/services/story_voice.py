"""Exact-text lookup for approved, authored heroine recordings."""
from functools import lru_cache
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
from threading import Lock
from time import monotonic
import wave

from app.services.story_artwork import firestore_client


COLLECTION = 'duolink_story_voice'
CATALOG = 'final_v1_heroine'
MANIFEST = 'approved_voice.json'
MAX_BYTES = 750_000
KEY = re.compile(r'[0-9a-f]{64}\Z')


def line_key(text):
    return sha256(text.encode('utf-8')).hexdigest()


def checked_wav(data, digest, size):
    if not isinstance(data, bytes) or not 0 < size == len(data) <= MAX_BYTES or sha256(data).hexdigest() != digest:
        raise ValueError('Invalid voice asset checksum or size')
    with wave.open(io.BytesIO(data)) as clip:
        if (clip.getnchannels(), clip.getsampwidth(), clip.getframerate()) != (1, 2, 24000):
            raise ValueError('Voice assets must be 24 kHz mono PCM16')
        frames = clip.getnframes()
        if not frames or len(clip.readframes(frames)) != frames * 2:
            raise ValueError('Incomplete voice asset')
    return data


class LocalStoryVoice:
    def __init__(self, directory):
        self.directory = Path(directory).resolve()
        manifest = json.loads((self.directory / MANIFEST).read_text(encoding='utf-8'))
        if manifest.get('schema') != 1 or not isinstance(manifest.get('clips'), list):
            raise ValueError('Invalid voice pack manifest')
        self.items = {}
        for clip in manifest['clips']:
            text, name, digest = (clip[field] for field in ('text', 'file', 'sha256'))
            path = (self.directory / name).resolve()
            key = line_key(text)
            if not text.strip() or key in self.items or not KEY.fullmatch(digest) or not path.is_relative_to(self.directory):
                raise ValueError('Invalid or duplicate voice mapping')
            self.items[key] = (path, digest)

    def has_clips(self):
        return bool(self.items)

    def find(self, text):
        entry = self.items.get(line_key(text))
        if entry is None:
            return None
        path, digest = entry
        size = path.stat().st_size
        if not 0 < size <= MAX_BYTES:
            raise ValueError('Invalid voice asset size')
        return checked_wav(path.read_bytes(), digest, size)


class CloudStoryVoice:
    def __init__(self, db):
        self.catalog = db.collection(COLLECTION).document(CATALOG)
        self.entries = {}
        self.expires = 0.0
        self.lock = Lock()

    def manifest(self):
        with self.lock:
            now = monotonic()
            if now >= self.expires:
                try:
                    data = self.catalog.get(timeout=5).to_dict() or {}
                    self.entries = data.get('clips', {}) if data.get('schema') == 1 else {}
                except Exception:
                    self.expires = now + 10
                    if not self.entries:
                        raise
                else:
                    self.expires = now + 60
            return self.entries

    def has_clips(self):
        return bool(self.manifest())

    def find(self, text):
        entry = self.manifest().get(line_key(text))
        if entry is None:
            return None
        digest, size = entry['sha256'], entry['size']
        if not KEY.fullmatch(digest) or type(size) is not int or not 0 < size <= MAX_BYTES:
            raise ValueError('Invalid cloud voice mapping')
        return self.audio(digest, size)

    @lru_cache(maxsize=32)
    def audio(self, digest, size):
        result = self.catalog.collection('audio').document(digest).get(timeout=5).to_dict() or {}
        return checked_wav(result.get('wav'), digest, size)


@lru_cache(maxsize=4)
def configured_pack(directory):
    return LocalStoryVoice(directory)


@lru_cache(maxsize=4)
def configured_cloud(key, project):
    return CloudStoryVoice(firestore_client(key, project))


def story_voice_sources():
    directory = os.getenv('DUOLINK_STORY_VOICE_PACK')
    if directory:
        yield lambda: configured_pack(directory)
    if os.getenv('DUOLINK_SHARED_STORY_VOICE') == '1':
        key, project = os.getenv('GOOGLE_APPLICATION_CREDENTIALS'), os.getenv('DUOLINK_FIREBASE_PROJECT_ID')
        if key and project:
            yield lambda: configured_cloud(key, project)
