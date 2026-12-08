"""SQLite persistence. No LLM call may run inside a write transaction."""
import hashlib
import hmac
import json
import secrets
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.schemas.common import TurnRequest
from app.schemas.game import ChatMessage, GameState, StoredMessage, TurnResult
from app.schemas.story_ai import MemoryFact, StoredMemory
from app.schemas.state_codec import restore_state


class SessionNotFound(Exception):
    pass


class AccessDenied(Exception):
    pass


class StateConflict(Exception):
    pass


class RequestConflict(Exception):
    pass


class SessionEnded(Exception):
    pass


@dataclass(frozen=True)
class AccountGameAccess:
    uid: str
    scope: str
    epoch: int

    def key(self) -> tuple[str, str, int]:
        return self.uid, self.scope, self.epoch


GameAccess = str | AccountGameAccess


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


SCHEMA = '''
CREATE TABLE IF NOT EXISTS game_sessions (
    session_id TEXT PRIMARY KEY,
    token_hash TEXT NOT NULL,
    state_json TEXT NOT NULL,
    state_version INTEGER NOT NULL CHECK (state_version >= 0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS game_session_owners (
    session_id TEXT PRIMARY KEY REFERENCES game_sessions(session_id) ON DELETE CASCADE,
    uid TEXT NOT NULL,
    owner_scope TEXT NOT NULL,
    owner_epoch INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_game_session_owner ON game_session_owners(uid, owner_scope, owner_epoch);
CREATE TABLE IF NOT EXISTS turn_requests (
    session_id TEXT NOT NULL REFERENCES game_sessions(session_id),
    request_id TEXT NOT NULL,
    request_json TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY(session_id, request_id)
);
CREATE TABLE IF NOT EXISTS chat_messages (
    message_id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES game_sessions(session_id),
    turn_id TEXT NOT NULL,
    speaker TEXT NOT NULL CHECK(speaker IN ('PLAYER', 'CHARACTER')),
    character_id TEXT,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(session_id, turn_id) REFERENCES turn_requests(session_id, request_id)
        DEFERRABLE INITIALLY DEFERRED
);
CREATE INDEX IF NOT EXISTS ix_messages_session ON chat_messages(session_id, message_id);
CREATE TABLE IF NOT EXISTS memory_facts (
    memory_id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES game_sessions(session_id),
    character_id TEXT NOT NULL,
    source_message_id INTEGER REFERENCES chat_messages(message_id),
    fact_type TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_memory_session_character ON memory_facts(session_id, character_id, memory_id);
CREATE TABLE IF NOT EXISTS story_narrations (
    session_id TEXT NOT NULL REFERENCES game_sessions(session_id),
    turn_id TEXT NOT NULL,
    ordering INTEGER NOT NULL,
    content TEXT NOT NULL,
    PRIMARY KEY(session_id,ordering),
    FOREIGN KEY(session_id,turn_id) REFERENCES turn_requests(session_id,request_id)
        DEFERRABLE INITIALLY DEFERRED
);
'''


class GameStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript(SCHEMA)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def write(self):
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            try:
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise

    def _authorized(self, db, session_id, token):
        row = db.execute('SELECT * FROM game_sessions WHERE session_id=?', (session_id,)).fetchone()
        if row is None:
            raise SessionNotFound(session_id)
        owner = db.execute('SELECT uid,owner_scope,owner_epoch FROM game_session_owners WHERE session_id=?', (session_id,)).fetchone()
        if isinstance(token, AccountGameAccess):
            if owner is None or tuple(owner) != token.key():
                raise AccessDenied()
        elif owner is not None or not token or not hmac.compare_digest(row['token_hash'], token_hash(token)):
            raise AccessDenied()
        return row

    def create_session(self, initial_state: GameState, owner: AccountGameAccess | None = None) -> tuple[GameState, str]:
        # Always generate server-side credentials and session ID.
        state = restore_state(initial_state.model_dump() | {
            'session_id': uuid4().hex, 'state_version': 0})
        token = secrets.token_urlsafe(32)
        now = utc_now()
        with self.write() as db:
            db.execute('INSERT INTO game_sessions VALUES (?,?,?,?,?,?)',
                       (state.session_id, token_hash(token), state.model_dump_json(), 0, now, now))
            if owner is not None:
                db.execute('INSERT INTO game_session_owners VALUES (?,?,?,?)', (state.session_id, *owner.key()))
        return state, token

    def latest_owned_session(self, owner: AccountGameAccess) -> str | None:
        with self.connection() as db:
            row = db.execute('''SELECT s.session_id FROM game_session_owners o JOIN game_sessions s USING (session_id)
                WHERE o.uid=? AND o.owner_scope=? AND o.owner_epoch=?
                ORDER BY s.updated_at DESC, s.session_id DESC LIMIT 1''', owner.key()).fetchone()
        return row['session_id'] if row else None

    def get_state(self, session_id: str, token: GameAccess) -> GameState:
        with self.connection() as db:
            return restore_state(self._authorized(db, session_id, token)['state_json'])

    def list_messages(self, session_id: str, token: GameAccess, limit=30, before_id=None) -> list[StoredMessage]:
        if not 1 <= limit <= 100:
            raise ValueError('limit must be 1..100')
        with self.connection() as db:
            self._authorized(db, session_id, token)
            rows = db.execute('''SELECT message_id, turn_id, speaker, character_id, content, created_at
                FROM chat_messages WHERE session_id=? AND (? IS NULL OR message_id < ?)
                ORDER BY message_id DESC LIMIT ?''', (session_id, before_id, before_id, limit)).fetchall()
        return [StoredMessage.model_validate(dict(row)) for row in reversed(rows)]

    @staticmethod
    def _existing(db, session_id, request):
        row = db.execute('SELECT request_json,result_json FROM turn_requests WHERE session_id=? AND request_id=?',
                         (session_id, request.request_id)).fetchone()
        if row is None:
            return None
        if TurnRequest.model_validate_json(row['request_json']) != request:
            raise RequestConflict('request_id reused with different payload')
        return TurnResult.model_validate_json(row['result_json'])

    def prepare_turn(self, session_id: str, token: GameAccess, request: TurnRequest) -> GameState | TurnResult:
        """Check request before expensive generation; commit_turn repeats checks atomically."""
        with self.connection() as db:
            db.execute('BEGIN')
            row = self._authorized(db, session_id, token)
            prior = self._existing(db, session_id, request)
            if prior is not None:
                return prior
            if row['state_version'] != request.expected_state_version:
                raise StateConflict()
            state = restore_state(row['state_json'])
            if state.story.ending_id:
                raise SessionEnded()
            return state

    def story_context(self, session_id: str, token: GameAccess, state: GameState, *, history_messages: int = 12):
        """Read a consistent snapshot, scoped to the active character and session."""
        if type(history_messages) is not int or not 2<=history_messages<=30:
            raise ValueError('history message budget outside 2..30')
        with self.connection() as db:
            db.execute('BEGIN')
            row = self._authorized(db, session_id, token)
            if state.session_id != session_id or row['state_version'] != state.state_version:
                raise StateConflict()
            character_id = state.scene.character_id
            messages = db.execute('''SELECT m.message_id, m.turn_id, m.speaker, m.character_id, m.content, m.created_at
                FROM chat_messages m WHERE m.session_id=? AND EXISTS (
                    SELECT 1 FROM chat_messages c WHERE c.session_id=m.session_id AND c.turn_id=m.turn_id
                    AND c.speaker='CHARACTER' AND c.character_id=?)
                ORDER BY m.message_id DESC LIMIT ?''', (session_id, character_id, history_messages)).fetchall()
            facts = db.execute('''SELECT f.fact_type,f.content,f.source_message_id FROM memory_facts f
                JOIN chat_messages m ON m.message_id=f.source_message_id AND m.session_id=f.session_id
                WHERE f.session_id=? AND f.character_id=? AND m.speaker='PLAYER'
                ORDER BY f.memory_id DESC LIMIT 20''', (session_id, character_id)).fetchall()
        memories = []
        seen = set()
        for fact in facts:
            memory = StoredMemory.model_validate(dict(fact))
            # Latest explicit declaration wins for single-valued facts; likes can coexist.
            key = (memory.fact_type, memory.content if memory.fact_type == 'likes' else None)
            if key not in seen:
                memories.append(memory)
                seen.add(key)
        return [StoredMessage.model_validate(dict(m)) for m in reversed(messages)], memories

    def commit_turn(self, session_id: str, token: GameAccess, request: TurnRequest,
                    approved_state: GameState, reply: ChatMessage,
                    memories: list[MemoryFact] | None = None, *, narration_bundle=None) -> TurnResult:
        """Commit only Director-approved state and messages; no rules are inferred here."""
        with self.write() as db:
            row = self._authorized(db, session_id, token)
            prior = self._existing(db, session_id, request)
            if prior is not None:
                return prior
            if row['state_version'] != request.expected_state_version:
                raise StateConflict()
            old = restore_state(row['state_json'])
            if old.story.ending_id:
                raise SessionEnded()
            state = restore_state(approved_state.model_dump())
            reply = ChatMessage.model_validate(reply.model_dump())
            if (state.session_id != session_id or state.world_id != old.world_id
                or state.scenario_version != old.scenario_version
                or state.scenario_digest != old.scenario_digest
                or state.state_version != old.state_version + 1):
                raise ValueError('invalid approved state identity/version')
            if reply.speaker != 'CHARACTER' or reply.character_id != state.scene.character_id:
                raise ValueError('reply must match the approved scene character')
            now = utc_now()
            messages = []
            for message in [ChatMessage(speaker='PLAYER', content=request.message), reply]:
                cursor = db.execute('''INSERT INTO chat_messages(session_id,turn_id,speaker,character_id,content,created_at)
                    VALUES(?,?,?,?,?,?)''', (session_id, request.request_id, message.speaker,
                    message.character_id, message.content, now))
                messages.append(StoredMessage(**message.model_dump(), message_id=cursor.lastrowid,
                                              turn_id=request.request_id, created_at=now))
            if state.world_id=='duolink_final':
                from app.services.final_narration import transition_cues
                # Joint work is executed after the selected NPC acceptance.
                # Reuse that natural first reply; do not call a second model
                # merely to change its present intention into a past tense.
                executed_work=(not old.final_story.facts.get('project_solution') and state.final_story.facts.get('project_solution'))
                finished_scene=any(status=='COMPLETED' and old.story.event_status.get(eid)!='COMPLETED' for eid,status in state.story.event_status.items())
                relationship_changed=old.relationships[old.scene.character_id].status!=state.relationships[state.scene.character_id].status
                cut_after_reply=executed_work or finished_scene or relationship_changed or old.final_story.day!=state.final_story.day or old.final_story.chapter!=state.final_story.chapter or bool(state.story.ending_id)
                narration_anchor=messages[1 if cut_after_reply else 0].message_id
                for i,content in enumerate(transition_cues(old,state,narration_bundle),1):
                    db.execute('INSERT INTO story_narrations VALUES (?,?,?,?)',
                        (session_id,request.request_id,narration_anchor*100+i,content))
                for key,source in state.final_story.disclosure_sources.items():
                    if source==request.request_id:state.final_story.disclosure_message_ids[key]=messages[0].message_id
            for candidate in memories or []:
                fact = MemoryFact.model_validate(candidate.model_dump())
                if fact.content not in request.message:
                    raise ValueError('memory must quote the current player message')
                db.execute('''INSERT INTO memory_facts(session_id,character_id,source_message_id,fact_type,content,created_at)
                    VALUES (?,?,?,?,?,?)''', (session_id, old.scene.character_id, messages[0].message_id,
                                             fact.fact_type, fact.content, now))
            result = TurnResult(turn_id=request.request_id, state_version=state.state_version,
                                messages=messages, scene=state.scene, story=state.story)
            db.execute('INSERT INTO turn_requests VALUES (?,?,?,?,?)',
                       (session_id, request.request_id, request.model_dump_json(), result.model_dump_json(), now))
            cursor = db.execute('UPDATE game_sessions SET state_json=?,state_version=?,updated_at=? WHERE session_id=? AND state_version=?',
                                (state.model_dump_json(), state.state_version, now, session_id, old.state_version))
            if cursor.rowcount != 1:
                raise StateConflict()
            return result
