PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY,
  status TEXT NOT NULL,
  current_frontier_hash TEXT NOT NULL,
  identity_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS objects (
  run_id TEXT NOT NULL,
  object_id TEXT NOT NULL,
  version INTEGER NOT NULL,
  kind TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  artifact_json TEXT NOT NULL,
  PRIMARY KEY (run_id, object_id, version),
  FOREIGN KEY (run_id) REFERENCES runs(run_id)
);

CREATE TABLE IF NOT EXISTS relations (
  run_id TEXT NOT NULL,
  frontier_hash TEXT NOT NULL,
  relation_name TEXT NOT NULL,
  relation_json TEXT NOT NULL,
  PRIMARY KEY (run_id, frontier_hash, relation_name)
);

CREATE TABLE IF NOT EXISTS events (
  run_id TEXT NOT NULL,
  event_ordinal INTEGER NOT NULL,
  event_id TEXT NOT NULL,
  event_json TEXT NOT NULL,
  PRIMARY KEY (run_id, event_ordinal),
  UNIQUE (run_id, event_id)
);

CREATE TABLE IF NOT EXISTS frontiers (
  run_id TEXT NOT NULL,
  frontier_hash TEXT NOT NULL,
  cycle_ordinal INTEGER NOT NULL,
  frontier_json TEXT NOT NULL,
  PRIMARY KEY (run_id, frontier_hash)
);

CREATE TABLE IF NOT EXISTS snapshots (
  run_id TEXT PRIMARY KEY,
  snapshot_hash TEXT NOT NULL UNIQUE,
  snapshot_json TEXT NOT NULL,
  FOREIGN KEY (run_id) REFERENCES runs(run_id)
);

CREATE TABLE IF NOT EXISTS idempotency_keys (
  run_id TEXT NOT NULL,
  idempotency_key TEXT NOT NULL,
  proposal_id TEXT NOT NULL,
  proposal_hash TEXT NOT NULL,
  decision_json TEXT NOT NULL,
  PRIMARY KEY (run_id, idempotency_key),
  UNIQUE (run_id, proposal_id)
);
