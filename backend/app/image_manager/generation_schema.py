"""Schema v2: durable local generation ledger and private asset index."""
SCHEMA = """
CREATE TABLE IF NOT EXISTS candidate_plans (
 candidate_id TEXT PRIMARY KEY REFERENCES candidates(candidate_id),
 scene_json TEXT NOT NULL, plans_json TEXT NOT NULL, plans_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS generation_jobs (
 job_id TEXT PRIMARY KEY REFERENCES generation_intents(job_id),
 plan_json TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'QUEUED',
 priority INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL,
 lease_token TEXT, lease_owner TEXT, lease_until REAL,
 attempt_id TEXT, deadline REAL, last_error TEXT,
 expected_cancel_version INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS generation_waiting ON generation_jobs(status,priority,created_at);
CREATE TABLE IF NOT EXISTS generation_attempts (
 attempt_id TEXT PRIMARY KEY, job_id TEXT NOT NULL REFERENCES generation_jobs(job_id),
 prompt_id TEXT NOT NULL UNIQUE, graph_hash TEXT NOT NULL, payload_json TEXT NOT NULL,
 status TEXT NOT NULL, created_at REAL NOT NULL, history_json TEXT, last_error TEXT
);
CREATE TABLE IF NOT EXISTS gpu_slot (
 slot INTEGER PRIMARY KEY CHECK(slot=1), job_id TEXT REFERENCES generation_jobs(job_id)
);
INSERT OR IGNORE INTO gpu_slot(slot,job_id) VALUES(1,NULL);
CREATE TABLE IF NOT EXISTS media_assets (
 asset_id TEXT PRIMARY KEY, owner_scope TEXT NOT NULL REFERENCES scopes(scope_id), owner_epoch INTEGER NOT NULL,
 job_id TEXT REFERENCES generation_jobs(job_id), output_node TEXT,
 purpose TEXT NOT NULL, intent_hash TEXT NOT NULL, semantic_json TEXT NOT NULL, style_id TEXT NOT NULL,
 file_path TEXT NOT NULL, sha256 TEXT NOT NULL, bytes INTEGER NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL,
 mode TEXT NOT NULL, transparent INTEGER NOT NULL DEFAULT 0,
 quality_status TEXT NOT NULL DEFAULT 'REVIEW_PENDING', visibility TEXT NOT NULL DEFAULT 'PRIVATE',
 share_approved INTEGER NOT NULL DEFAULT 0, reuse_scope TEXT NOT NULL DEFAULT 'NONE',
 lifecycle TEXT NOT NULL DEFAULT 'ACTIVE', version INTEGER NOT NULL DEFAULT 1,
 UNIQUE(job_id,output_node)
);
CREATE INDEX IF NOT EXISTS media_asset_reuse ON media_assets(owner_scope,purpose,intent_hash,quality_status,lifecycle);
"""
