-- The first version: workflows, runs, steps and the history of what happened
CREATE TABLE IF NOT EXISTS workflows (
  name TEXT NOT NULL, version INTEGER NOT NULL, definition TEXT NOT NULL, created_at REAL NOT NULL, PRIMARY KEY (name, version));
CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY, workflow TEXT NOT NULL, version INTEGER NOT NULL, request_key TEXT UNIQUE, input TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('running', 'done', 'failed', 'cancelled')), created_at REAL NOT NULL, finished_at REAL,
  FOREIGN KEY (workflow, version) REFERENCES workflows (name, version));
CREATE TABLE IF NOT EXISTS steps (
  run_id TEXT NOT NULL REFERENCES runs (id), id TEXT NOT NULL, task TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('waiting', 'ready', 'running', 'done', 'failed', 'cancelled')),
  attempts INTEGER NOT NULL DEFAULT 0, token INTEGER NOT NULL DEFAULT 0, run_after REAL NOT NULL DEFAULT 0,
  worker TEXT, lease_until REAL, output TEXT, error TEXT, PRIMARY KEY (run_id, id));
CREATE INDEX IF NOT EXISTS steps_to_do ON steps (status, run_after);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL REFERENCES runs (id), step_id TEXT, type TEXT NOT NULL,
  detail TEXT NOT NULL DEFAULT '', at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS events_by_run ON events (run_id, id);
