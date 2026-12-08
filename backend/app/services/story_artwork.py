"""Versioned Firestore catalog for shared, authored final-story artwork."""

from functools import lru_cache
from hashlib import sha256
import os
from threading import Lock
from time import monotonic

COLLECTION = "duolink_story_artwork"
CATALOG = "final_v1"
CHUNK_SIZE = 512 * 1024
MAX_IMAGE_SIZE = 32 * 1024 * 1024
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


class ArtworkUnavailable(Exception):
    pass


def scene_slots(scene, items):
    """Resolve only the current server-confirmed scene, including its fallback."""
    if scene["remote"]:
        return {}
    location = scene["location_id"]
    cg = scene["cg_id"]
    if cg and cg in items:
        locations = items[cg].get("locations", ())
        if location in locations:
            slots = {"cg": cg}
            if cg == "cg_happy_ending" and scene["ending_id"] == "HAPPY":
                epilogue = "cg_happy_wedding_photo"
                if epilogue in items:
                    slots["epilogue"] = epilogue
            return slots
    slots = {"background": location} if location in items else {}
    if scene["character_id"] == "character_01" and scene["appearance_id"] == "seoyoon_base_v1":
        for emotion in (scene["emotion"], "neutral"):
            key = f"{scene['outfit_id']}/{emotion}"
            if key in items:
                slots["character"] = key
                break
    return slots


class StoryArtwork:
    def __init__(self, db):
        self.db = db
        self.root = db.collection(COLLECTION)
        self._items = {}
        self._expires = 0.0
        self._lock = Lock()

    def items(self):
        with self._lock:
            now = monotonic()
            if now >= self._expires:
                try:
                    catalog = self.root.document(CATALOG).get(timeout=5).to_dict() or {}
                    self._items = catalog.get("items", {}) if catalog.get("schema") == 1 else {}
                except Exception as exc:
                    self._expires = now + 10
                    if not self._items:
                        raise ArtworkUnavailable from exc
                else:
                    self._expires = now + 60
            return self._items

    def image(self, item):
        size = item["size"]
        if not isinstance(size, int) or not 0 < size <= MAX_IMAGE_SIZE:
            raise ArtworkUnavailable
        return self._image(item["sha256"], size)

    @lru_cache(maxsize=20)
    def _image(self, digest, size):
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ArtworkUnavailable
        chunks = self.root.document(CATALOG).collection("blobs").document(digest).collection("chunks")
        count = (size + CHUNK_SIZE - 1) // CHUNK_SIZE
        refs = [chunks.document(f"{i:03d}") for i in range(count)]
        try:
            parts = {snap.id: snap.to_dict()["data"] for snap in self.db.get_all(refs, timeout=7) if snap.exists}
            content = b"".join(parts[ref.id] for ref in refs)
        except Exception as exc:
            raise ArtworkUnavailable from exc
        if len(content) != size or not content.startswith(PNG_MAGIC) or sha256(content).hexdigest() != digest:
            raise ArtworkUnavailable
        return content


@lru_cache(maxsize=1)
def configured_artwork():
    key = os.getenv("DUOLINK_STORY_ARTWORK_KEY")
    project = os.getenv("DUOLINK_STORY_ARTWORK_PROJECT")
    if not key or not project:
        return None
    return StoryArtwork(firestore_client(key, project))


def firestore_client(key, project):
    import firebase_admin
    from firebase_admin import credentials, firestore

    credential = credentials.Certificate(key)
    if credential.project_id != project:
        raise ArtworkUnavailable("Artwork credential project mismatch")
    try:
        app = firebase_admin.get_app("duolink-story-artwork")
    except ValueError:
        app = firebase_admin.initialize_app(credential, {"projectId": project}, name="duolink-story-artwork")
    if app.project_id != project:
        raise ArtworkUnavailable("Artwork app project mismatch")
    return firestore.client(app)
