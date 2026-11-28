SCHEMA='''
CREATE TABLE IF NOT EXISTS recovery_events (
 event_id TEXT PRIMARY KEY, kind TEXT NOT NULL, actor_id TEXT NOT NULL,
 payload_json TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS recovery_files (
 candidate_id TEXT PRIMARY KEY, scan_id TEXT NOT NULL, file_path TEXT NOT NULL,
 fingerprint TEXT NOT NULL, sha256 TEXT NOT NULL, bytes INTEGER NOT NULL,
 quarantine_path TEXT NOT NULL UNIQUE, status TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS recovery_file_scan ON recovery_files(scan_id,status);
'''
