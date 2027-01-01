-- Steps can be skipped, and finished steps can be undone. SQLite cannot change a CHECK rule, so both tables are rebuilt
CREATE TABLE runs_new (
  id TEXT PRIMARY KEY, workflow TEXT NOT NULL, version INTEGER NOT NULL, request_key TEXT UNIQUE, input TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('running', 'done', 'failed', 'cancelled', 'undoing', 'undone', 'undo_failed')),
  created_at REAL NOT NULL, finished_at REAL, FOREIGN KEY (workflow, version) REFERENCES workflows (name, version));
INSERT INTO runs_new SELECT id, workflow, version, request_key, input, status, created_at, finished_at FROM runs ORDER BY rowid;
DROP TABLE runs;
ALTER TABLE runs_new RENAME TO runs;
CREATE INDEX runs_by_time ON runs (created_at);

CREATE TABLE steps_new (
  run_id TEXT NOT NULL REFERENCES runs (id), id TEXT NOT NULL, task TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('waiting', 'ready', 'running', 'done', 'failed', 'cancelled', 'skipped')),
  attempts INTEGER NOT NULL DEFAULT 0, token INTEGER NOT NULL DEFAULT 0, run_after REAL NOT NULL DEFAULT 0,
  worker TEXT, lease_until REAL, input TEXT, output TEXT, error TEXT, undo_of TEXT, PRIMARY KEY (run_id, id));
INSERT INTO steps_new (run_id, id, task, status, attempts, token, run_after, worker, lease_until, output, error)
  SELECT run_id, id, task, status, attempts, token, run_after, worker, lease_until, output, error FROM steps ORDER BY rowid;
DROP TABLE steps;
ALTER TABLE steps_new RENAME TO steps;
CREATE INDEX steps_to_do ON steps (status, run_after);
