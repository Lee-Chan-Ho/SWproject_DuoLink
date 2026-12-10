"""Transactional foundation. No GPU, network, or filesystem asset I/O in transactions."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4
from app.image_manager.generation_schema import SCHEMA as GENERATION_SCHEMA

from app.media_api.schemas import (
    CommitEvent, CommitReceipt, ContextKey, ElementPatch, PrepareRequest,
    PreparedComposition, RegisterScope, SceneComposition,
)


class RepositoryError(Exception):
    def __init__(self, code: str, status: int = 409):
        self.code, self.status = code, status
        super().__init__(code)


def canonical(value: dict) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value: dict) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def wal_supported(version: tuple[int, ...]) -> bool:
    return (version >= (3, 51, 3) or (3, 50, 7) <= version < (3, 51, 0)
            or (3, 44, 6) <= version < (3, 45, 0))


SCHEMA = """
CREATE TABLE IF NOT EXISTS scopes (
 scope_id TEXT PRIMARY KEY, kind TEXT NOT NULL, principal_id TEXT NOT NULL,
 auth_epoch INTEGER NOT NULL, lifecycle_epoch INTEGER NOT NULL DEFAULT 1,
 status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','DELETE_PENDING','DELETED')),
 deletion_id TEXT UNIQUE
);
CREATE TABLE IF NOT EXISTS candidates (
 candidate_id TEXT PRIMARY KEY, owner_scope TEXT NOT NULL REFERENCES scopes(scope_id),
 payload_hash TEXT NOT NULL, request_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS contexts (
 context_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, state_version INTEGER NOT NULL,
 scene_id TEXT NOT NULL, scene_revision INTEGER NOT NULL,
 candidate_id TEXT NOT NULL REFERENCES candidates(candidate_id), payload_hash TEXT NOT NULL,
 owner_scope TEXT NOT NULL REFERENCES scopes(scope_id), owner_epoch INTEGER NOT NULL,
 UNIQUE(session_id,state_version,scene_id,scene_revision)
);
CREATE TABLE IF NOT EXISTS compositions (
 context_id TEXT NOT NULL REFERENCES contexts(context_id), revision INTEGER NOT NULL,
 composition_id TEXT NOT NULL UNIQUE, body_json TEXT NOT NULL,
 PRIMARY KEY(context_id,revision)
);
CREATE TABLE IF NOT EXISTS heads (
 context_id TEXT PRIMARY KEY, revision INTEGER NOT NULL,
 FOREIGN KEY(context_id,revision) REFERENCES compositions(context_id,revision)
);
CREATE TABLE IF NOT EXISTS receipts (
 event_id TEXT PRIMARY KEY, event_hash TEXT NOT NULL, receipt_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS generation_intents (
 job_id TEXT PRIMARY KEY, context_id TEXT NOT NULL REFERENCES contexts(context_id),
 owner_scope TEXT NOT NULL REFERENCES scopes(scope_id), owner_epoch INTEGER NOT NULL,
 element_id TEXT NOT NULL, intent_hash TEXT NOT NULL, intent_json TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'QUEUED', cancel_version INTEGER NOT NULL DEFAULT 0,
 UNIQUE(context_id,element_id,intent_hash)
);
CREATE INDEX IF NOT EXISTS jobs_owner_status ON generation_intents(owner_scope,status);
"""


class MediaRepository:
    def __init__(self, path: Path, *, journal_mode: str = "DELETE"):
        self.path = Path(path)
        if journal_mode not in ("DELETE", "WAL"):
            raise ValueError("Unsupported journal mode")
        if journal_mode == "WAL" and not wal_supported(sqlite3.sqlite_version_info):
            raise RuntimeError("WAL requires SQLite 3.51.3+ or a verified fixed backport")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as connection:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2, 3, 4):
                raise RuntimeError("Unsupported media database schema version")
            # Only an enumerated journal mode is interpolated, never a caller's SQL.
            actual = connection.execute(f"PRAGMA journal_mode={journal_mode}").fetchone()[0]
            if actual.upper() != journal_mode:
                raise RuntimeError("Could not set requested SQLite journal mode")
            connection.executescript(SCHEMA)
            connection.executescript(GENERATION_SCHEMA)
            current_version=connection.execute('PRAGMA user_version').fetchone()[0]
            target_version=max(2,version,current_version)
            if target_version>4: raise RuntimeError('Unsupported media database schema version')
            connection.execute(f'PRAGMA user_version={target_version}')

    @contextmanager
    def connection(self):
        connection = sqlite3.connect(self.path, isolation_level=None, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=5000")
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def transaction(self):
        with self.connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise

    @staticmethod
    def scope(connection, scope_id: str, *, epoch: int | None = None):
        row = connection.execute("SELECT * FROM scopes WHERE scope_id=?", (scope_id,)).fetchone()
        if row is None:
            raise RepositoryError("SCOPE_NOT_FOUND", 404)
        if row["status"] != "ACTIVE" or (epoch is not None and row["lifecycle_epoch"] != epoch):
            raise RepositoryError("SCOPE_INACTIVE")
        return row

    def register_scope(self, request: RegisterScope) -> dict:
        """Called only after B verifies the session/account, never from a commit event."""
        with self.transaction() as connection:
            row = connection.execute("SELECT * FROM scopes WHERE scope_id=?", (request.scope_id,)).fetchone()
            if row is not None:
                self.scope(connection, request.scope_id)
                if any(row[name] != getattr(request, name) for name in ("kind", "principal_id", "auth_epoch")):
                    raise RepositoryError("SCOPE_REGISTRATION_CONFLICT")
                return dict(row)
            connection.execute(
                "INSERT INTO scopes(scope_id,kind,principal_id,auth_epoch) VALUES(?,?,?,?)",
                (request.scope_id, request.kind, request.principal_id, request.auth_epoch),
            )
            return dict(self.scope(connection, request.scope_id))

    def prepare(self, request: PrepareRequest, connection=None) -> PreparedComposition:
        if connection is None:
            with self.transaction() as connection:
                return self.prepare(request, connection)
        payload_hash = digest(request.model_dump(exclude={"candidate_id"}))
        self.scope(connection, request.owner_scope, epoch=request.owner_epoch)
        row = connection.execute("SELECT * FROM candidates WHERE candidate_id=?", (request.candidate_id,)).fetchone()
        if row is not None:
            if row["payload_hash"] != payload_hash:
                raise RepositoryError("CANDIDATE_PAYLOAD_CONFLICT")
        else:
            connection.execute("INSERT INTO candidates VALUES(?,?,?,?)", (
                request.candidate_id, request.owner_scope, payload_hash, request.model_dump_json(),
            ))
        return PreparedComposition(candidate_id=request.candidate_id, payload_hash=payload_hash)

    def receive_commit(self, event: CommitEvent) -> CommitReceipt:
        event_hash = digest(event.model_dump())
        with self.transaction() as connection:
            old = connection.execute("SELECT * FROM receipts WHERE event_id=?", (event.commit_event_id,)).fetchone()
            if old is not None:
                if old["event_hash"] != event_hash:
                    raise RepositoryError("EVENT_PAYLOAD_CONFLICT")
                return CommitReceipt.model_validate_json(old["receipt_json"])
            candidate = connection.execute("SELECT * FROM candidates WHERE candidate_id=?", (event.candidate_id,)).fetchone()
            if candidate is None:
                raise RepositoryError("CANDIDATE_NOT_FOUND", 404)
            prepared = PrepareRequest.model_validate_json(candidate["request_json"])
            key_fields = set(ContextKey.model_fields)
            if (candidate["payload_hash"] != event.payload_hash
                    or prepared.owner_scope != event.owner_scope
                    or prepared.owner_epoch != event.owner_epoch
                    or prepared.body.model_dump(include=key_fields) != event.model_dump(include=key_fields)
                    or prepared.generation_intents != event.generation_intents):
                raise RepositoryError("CANDIDATE_COMMIT_MISMATCH")
            scope = connection.execute("SELECT * FROM scopes WHERE scope_id=?", (event.owner_scope,)).fetchone()
            if scope is None:
                raise RepositoryError("SCOPE_NOT_FOUND", 404)
            composition_id = None
            revision = None
            status = "CANCELLED"
            if scope["status"] == "ACTIVE" and scope["lifecycle_epoch"] == event.owner_epoch:
                existing = connection.execute("SELECT * FROM contexts WHERE context_id=?", (event.context_id,)).fetchone()
                if existing is not None:
                    if existing["candidate_id"] != event.candidate_id or existing["payload_hash"] != event.payload_hash:
                        raise RepositoryError("CONTEXT_PAYLOAD_CONFLICT")
                    first = connection.execute(
                        "SELECT composition_id FROM compositions WHERE context_id=? AND revision=1", (event.context_id,),
                    ).fetchone()
                    composition_id = first["composition_id"]
                else:
                    duplicate = connection.execute(
                        "SELECT context_id FROM contexts WHERE session_id=? AND state_version=? AND scene_id=? AND scene_revision=?",
                        (event.session_id, event.state_version, event.scene_id, event.scene_revision),
                    ).fetchone()
                    if duplicate is not None:
                        raise RepositoryError("CONTEXT_KEY_CONFLICT")
                    connection.execute("INSERT INTO contexts VALUES(?,?,?,?,?,?,?,?,?)", (
                        event.context_id, event.session_id, event.state_version, event.scene_id, event.scene_revision,
                        event.candidate_id, event.payload_hash, event.owner_scope, event.owner_epoch,
                    ))
                    composition_id = "cmp_" + uuid4().hex
                    snapshot = SceneComposition(**prepared.body.model_dump(), context_id=event.context_id,
                                                composition_id=composition_id, composition_revision=1)
                    connection.execute("INSERT INTO compositions VALUES(?,?,?,?)", (
                        event.context_id, 1, composition_id, snapshot.model_dump_json(),
                    ))
                    connection.execute("INSERT INTO heads VALUES(?,?)", (event.context_id, 1))
                    for intent in event.generation_intents:
                        connection.execute(
                            "INSERT INTO generation_intents(job_id,context_id,owner_scope,owner_epoch,element_id,intent_hash,intent_json) VALUES(?,?,?,?,?,?,?)",
                            ("job_" + uuid4().hex, event.context_id, event.owner_scope, event.owner_epoch,
                             intent.target_element_id, intent.intent_hash, intent.model_dump_json()),
                        )
                status, revision = "APPLIED", 1
            receipt = CommitReceipt(commit_event_id=event.commit_event_id, context_id=event.context_id,
                                    status=status, composition_id=composition_id, composition_revision=revision)
            connection.execute("INSERT INTO receipts VALUES(?,?,?)", (
                event.commit_event_id, event_hash, receipt.model_dump_json(),
            ))
            return receipt

    def _head(self, connection, context_id: str, owner_epoch: int | None = None):
        context = connection.execute("SELECT * FROM contexts WHERE context_id=?", (context_id,)).fetchone()
        if context is None:
            raise RepositoryError("CONTEXT_NOT_FOUND", 404)
        self.scope(connection, context["owner_scope"], epoch=owner_epoch or context["owner_epoch"])
        row = connection.execute(
            "SELECT c.body_json FROM heads h JOIN compositions c ON c.context_id=h.context_id AND c.revision=h.revision WHERE h.context_id=?",
            (context_id,),
        ).fetchone()
        return SceneComposition.model_validate_json(row["body_json"])

    def get_head(self, context_id: str) -> SceneComposition:
        with self.transaction() as connection:
            return self._head(connection, context_id)

    def patch_element(self, context_id: str, patch: ElementPatch) -> SceneComposition:
        """Caller must separately verify file ownership and quality before this storage operation."""
        with self.transaction() as connection:
            head = self._head(connection, context_id, patch.owner_epoch)
            if head.composition_revision != patch.expected_head_revision:
                raise RepositoryError("HEAD_REVISION_CONFLICT")
            if head.render_mode != "LAYERED":
                raise RepositoryError("PATCH_MODE_CONFLICT")
            target = next((item for item in head.elements if item.element_id == patch.element_id), None)
            if target is None or target.asset_id != patch.expected_asset_id or target.intent_hash != patch.expected_intent_hash:
                raise RepositoryError("ELEMENT_INTENT_CONFLICT")
            value = head.model_dump()
            value.update(composition_id="cmp_" + uuid4().hex, composition_revision=head.composition_revision + 1)
            for item in value["elements"]:
                if item["element_id"] == patch.element_id:
                    item["asset_id"] = patch.new_asset_id
            updated = SceneComposition.model_validate(value)
            connection.execute("INSERT INTO compositions VALUES(?,?,?,?)", (
                context_id, updated.composition_revision, updated.composition_id, updated.model_dump_json(),
            ))
            changed = connection.execute("UPDATE heads SET revision=? WHERE context_id=? AND revision=?", (
                updated.composition_revision, context_id, patch.expected_head_revision,
            )).rowcount
            if changed != 1:
                raise RepositoryError("HEAD_REVISION_CONFLICT")
            return updated

    def merge_element(self, context_id: str, patch: ElementPatch, *, attempts: int = 3) -> SceneComposition:
        for _ in range(attempts):
            try:
                return self.patch_element(context_id, patch)
            except RepositoryError as error:
                if error.code != "HEAD_REVISION_CONFLICT":
                    raise
                latest = self.get_head(context_id)
                patch = patch.model_copy(update={"expected_head_revision": latest.composition_revision})
        raise RepositoryError("RECONCILIATION_REQUIRED")

    def delete_scope(self, scope_id: str, deletion_id: str) -> dict:
        """Logical fence only. Physical deletion is a later reconciliation workflow."""
        with self.transaction() as connection:
            row = connection.execute("SELECT * FROM scopes WHERE scope_id=?", (scope_id,)).fetchone()
            if row is None:
                raise RepositoryError("SCOPE_NOT_FOUND", 404)
            duplicate = connection.execute("SELECT scope_id FROM scopes WHERE deletion_id=?", (deletion_id,)).fetchone()
            if duplicate is not None and duplicate["scope_id"] != scope_id:
                raise RepositoryError("DELETION_ID_CONFLICT")
            if row["status"] == "ACTIVE":
                connection.execute("UPDATE scopes SET lifecycle_epoch=lifecycle_epoch+1,status='DELETE_PENDING',deletion_id=? WHERE scope_id=?", (deletion_id, scope_id))
                connection.execute("UPDATE generation_intents SET status='CANCELLED',cancel_version=cancel_version+1 WHERE owner_scope=? AND status!='CANCELLED'", (scope_id,))
            return dict(connection.execute("SELECT * FROM scopes WHERE scope_id=?", (scope_id,)).fetchone())
