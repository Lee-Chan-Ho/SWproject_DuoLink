SCHEMA = '''
CREATE TABLE IF NOT EXISTS upload_jobs (
 asset_id TEXT PRIMARY KEY REFERENCES media_assets(asset_id), expected_version INTEGER NOT NULL,
 owner_epoch INTEGER NOT NULL, status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
 next_attempt REAL NOT NULL DEFAULT 0, lease_token TEXT, lease_until REAL, current_attempt TEXT, last_error TEXT
);
CREATE TABLE IF NOT EXISTS upload_attempts (
 attempt_id TEXT PRIMARY KEY, asset_id TEXT NOT NULL REFERENCES media_assets(asset_id),
 asset_version INTEGER NOT NULL, owner_scope TEXT NOT NULL, owner_epoch INTEGER NOT NULL,
 lease_token TEXT NOT NULL, image_key TEXT NOT NULL UNIQUE, manifest_key TEXT NOT NULL UNIQUE,
 image_sha TEXT NOT NULL, manifest_sha TEXT NOT NULL, manifest_json TEXT NOT NULL,
 phase TEXT NOT NULL, writer_finished INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL,
 image_version TEXT, manifest_version TEXT, last_error TEXT
);
CREATE TABLE IF NOT EXISTS remote_heads (
 asset_id TEXT PRIMARY KEY REFERENCES media_assets(asset_id), asset_version INTEGER NOT NULL,
 attempt_id TEXT NOT NULL REFERENCES upload_attempts(attempt_id), synced_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS storage_deletions (
 scope_id TEXT PRIMARY KEY, deletion_id TEXT NOT NULL UNIQUE, scope_epoch INTEGER NOT NULL,
 state TEXT NOT NULL, journal_key TEXT NOT NULL, created_at REAL NOT NULL, last_error TEXT
);
CREATE TABLE IF NOT EXISTS recovery_quarantine (
 quarantine_id TEXT PRIMARY KEY, manifest_sha TEXT NOT NULL UNIQUE, manifest_json TEXT NOT NULL,
 reason TEXT NOT NULL, created_at REAL NOT NULL
);
'''
