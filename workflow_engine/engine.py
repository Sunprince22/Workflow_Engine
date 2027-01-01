"""The engine. All state lives in the database, so any process can stop at any moment and another can carry on.

Three ideas do most of the work:
  lease  A worker borrows a step for a short time and keeps renewing. If it dies, the lease runs out and the step is free again.
  token  Every time a step is handed out it gets a new number. A slow worker that comes back with an old number is ignored.
  key    Each step has one key that never changes between attempts, so a task can avoid doing outside work twice.
"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

from .definition import resolve, validate

SCHEMA = """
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
"""


class NotFound(LookupError):
    pass


class Conflict(RuntimeError):
    pass


@dataclass(frozen=True)
class Claim:
    """A step that has been handed to a worker."""
    run_id: str
    step_id: str
    task: str
    input: Any
    attempt: int
    token: int
    timeout_seconds: float

    @property
    def key(self) -> str:
        return f"{self.run_id}:{self.step_id}"


class Engine:
    def __init__(self, path: str | Path, clock: Callable[[], float] = time.time):
        self.path, self.clock = str(path), clock
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        db = self._connect()
        try:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(SCHEMA)
        finally:
            db.close()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    @contextmanager
    def _tx(self, write: bool = True) -> Iterator[sqlite3.Connection]:
        """One all-or-nothing change. Writers take turns, which is what stops two workers taking the same step."""
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    def _event(self, db, run_id: str, step_id: str | None, kind: str, detail: str = "") -> None:
        db.execute("INSERT INTO events (run_id, step_id, type, detail, at) VALUES (?, ?, ?, ?, ?)", (run_id, step_id, kind, detail[:2000], self.clock()))

    # ---- workflows

    def register(self, raw: Any) -> dict:
        """Save a workflow. A changed workflow becomes a new version; runs already going keep the version they started with."""
        definition = validate(raw)
        text = json.dumps(definition, sort_keys=True)
        with self._tx() as db:
            last = db.execute("SELECT version, definition FROM workflows WHERE name = ? ORDER BY version DESC LIMIT 1", (definition["name"],)).fetchone()
            if last and last["definition"] == text:
                return {"name": definition["name"], "version": last["version"]}
            version = (last["version"] if last else 0) + 1
            db.execute("INSERT INTO workflows VALUES (?, ?, ?, ?)", (definition["name"], version, text, self.clock()))
            return {"name": definition["name"], "version": version}

    def workflows(self) -> list[dict]:
        with self._tx(write=False) as db:
            rows = db.execute("SELECT name, MAX(version) AS version, definition FROM workflows GROUP BY name ORDER BY name").fetchall()
        return [{"name": r["name"], "version": r["version"], "steps": json.loads(r["definition"])["steps"]} for r in rows]

    def _definition(self, db, name: str, version: int) -> dict[str, dict]:
        row = db.execute("SELECT definition FROM workflows WHERE name = ? AND version = ?", (name, version)).fetchone()
        return {s["id"]: s for s in json.loads(row["definition"])["steps"]}

    # ---- runs

    def start(self, workflow: str, run_input: Any = None, request_key: str | None = None) -> str:
        """Start a run. Sending the same request_key again returns the first run instead of starting another."""
        now, text = self.clock(), json.dumps({} if run_input is None else run_input)
        with self._tx() as db:
            if request_key and (old := db.execute("SELECT id, workflow, input FROM runs WHERE request_key = ?", (request_key,)).fetchone()):
                if (old["workflow"], old["input"]) != (workflow, text):
                    raise Conflict("this request key was already used for a different run")
                return old["id"]
            row = db.execute("SELECT version FROM workflows WHERE name = ? ORDER BY version DESC LIMIT 1", (workflow,)).fetchone()
            if not row:
                raise NotFound(f"there is no workflow called '{workflow}'")
            run_id = uuid.uuid4().hex[:12]
            db.execute("INSERT INTO runs (id, workflow, version, request_key, input, status, created_at) VALUES (?, ?, ?, ?, ?, 'running', ?)",
                       (run_id, workflow, row["version"], request_key, text, now))
            for step in self._definition(db, workflow, row["version"]).values():
                first = not step["needs"]
                db.execute("INSERT INTO steps (run_id, id, task, status, run_after) VALUES (?, ?, ?, ?, ?)",
                           (run_id, step["id"], step["task"], "ready" if first else "waiting", now + step["delay_seconds"] if first else 0))
            self._event(db, run_id, None, "run_started", f"{workflow} version {row['version']}")
            return run_id

    def _run(self, db, run_id: str) -> sqlite3.Row:
        row = db.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if not row:
            raise NotFound(f"there is no run '{run_id}'")
        return row

    def runs(self, limit: int = 50) -> list[dict]:
        with self._tx(write=False) as db:
            rows = db.execute("SELECT id, workflow, version, status, created_at, finished_at FROM runs ORDER BY created_at DESC, rowid DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def run(self, run_id: str) -> dict:
        """Everything about one run, for a screen or a person."""
        with self._tx(write=False) as db:
            run = dict(self._run(db, run_id))
            definition = self._definition(db, run["workflow"], run["version"])
            steps = [dict(r) for r in db.execute("SELECT * FROM steps WHERE run_id = ? ORDER BY rowid", (run_id,))]
            events = [dict(r) for r in db.execute("SELECT id, step_id, type, detail, at FROM events WHERE run_id = ? ORDER BY id", (run_id,))]
        for step in steps:
            step["needs"] = definition[step["id"]]["needs"]
            step["max_attempts"] = definition[step["id"]]["max_attempts"]
            step["output"] = json.loads(step["output"]) if step["output"] is not None else None
        run["input"] = json.loads(run["input"])
        return {**run, "steps": steps, "events": events}

    def cancel(self, run_id: str) -> None:
        with self._tx() as db:
            if self._run(db, run_id)["status"] != "running":
                raise Conflict("only a running run can be cancelled")
            db.execute("UPDATE steps SET status = 'cancelled', worker = NULL, lease_until = NULL WHERE run_id = ? AND status IN ('waiting', 'ready', 'running')", (run_id,))
            db.execute("UPDATE runs SET status = 'cancelled', finished_at = ? WHERE id = ?", (self.clock(), run_id))
            self._event(db, run_id, None, "run_cancelled")

    def retry(self, run_id: str) -> None:
        """Carry on a failed run from where it stopped. Finished steps are not done again."""
        now = self.clock()
        with self._tx() as db:
            run = self._run(db, run_id)
            if run["status"] != "failed":
                raise Conflict("only a failed run can be retried")
            db.execute("UPDATE steps SET status = 'ready', attempts = 0, run_after = ?, error = NULL WHERE run_id = ? AND status = 'failed'", (now, run_id))
            db.execute("UPDATE steps SET status = 'waiting', attempts = 0 WHERE run_id = ? AND status = 'cancelled'", (run_id,))
            db.execute("UPDATE runs SET status = 'running', finished_at = NULL WHERE id = ?", (run_id,))
            self._event(db, run_id, None, "run_retried")
            self._move_on(db, run)

    # ---- steps, used by workers

    def claim(self, worker: str, tasks: Iterable[str], lease_seconds: float = 10) -> Claim | None:
        """Hand one step to a worker, or None when there is nothing to do."""
        tasks = list(tasks)
        if not tasks:
            return None
        marks = ",".join("?" * len(tasks))
        while True:
            now = self.clock()
            with self._tx() as db:
                row = db.execute(
                    f"""SELECT s.*, r.workflow, r.version, r.input AS run_input FROM steps s JOIN runs r ON r.id = s.run_id
                        WHERE r.status = 'running' AND s.task IN ({marks})
                          AND ((s.status = 'ready' AND s.run_after <= ?) OR (s.status = 'running' AND s.lease_until <= ?))
                        ORDER BY s.run_after, s.rowid LIMIT 1""", (*tasks, now, now)).fetchone()
                if not row:
                    return None
                step = self._definition(db, row["workflow"], row["version"])[row["id"]]
                if row["status"] == "running":
                    self._event(db, row["run_id"], row["id"], "worker_lost", f"{row['worker']} stopped answering on attempt {row['attempts']}")
                    if row["attempts"] >= step["max_attempts"]:
                        self._fail_for_good(db, row["run_id"], row["id"], f"the worker was lost on attempt {row['attempts']}, the last one allowed")
                        continue
                outputs = {r["id"]: json.loads(r["output"]) for r in db.execute("SELECT id, output FROM steps WHERE run_id = ? AND status = 'done'", (row["run_id"],))}
                try:
                    step_input = resolve(step["input"], json.loads(row["run_input"]), outputs)
                except KeyError as problem:
                    self._fail_for_good(db, row["run_id"], row["id"], str(problem.args[0]))
                    continue
                attempt, token = row["attempts"] + 1, row["token"] + 1
                db.execute("UPDATE steps SET status = 'running', attempts = ?, token = ?, worker = ?, lease_until = ? WHERE run_id = ? AND id = ?",
                           (attempt, token, worker, now + lease_seconds, row["run_id"], row["id"]))
                self._event(db, row["run_id"], row["id"], "step_started", f"attempt {attempt} on {worker}")
                return Claim(row["run_id"], row["id"], row["task"], step_input, attempt, token, step["timeout_seconds"])

    def _still_mine(self, db, claim: Claim) -> sqlite3.Row | None:
        return db.execute("SELECT * FROM steps WHERE run_id = ? AND id = ? AND status = 'running' AND token = ?", (claim.run_id, claim.step_id, claim.token)).fetchone()

    def heartbeat(self, claim: Claim, lease_seconds: float = 10) -> bool:
        """Keep a step. False means it was taken away, so the worker should stop."""
        with self._tx() as db:
            if not self._still_mine(db, claim):
                return False
            db.execute("UPDATE steps SET lease_until = ? WHERE run_id = ? AND id = ?", (self.clock() + lease_seconds, claim.run_id, claim.step_id))
            return True

    def complete(self, claim: Claim, output: Any = None) -> bool:
        """Save a result and open the steps that were waiting for it. Both happen together or not at all."""
        text = json.dumps(output)
        with self._tx() as db:
            if not self._still_mine(db, claim):
                if db.execute("SELECT 1 FROM runs WHERE id = ?", (claim.run_id,)).fetchone():
                    self._event(db, claim.run_id, claim.step_id, "late_result_ignored", f"attempt {claim.attempt}")
                return False
            db.execute("UPDATE steps SET status = 'done', output = ?, error = NULL, worker = NULL, lease_until = NULL WHERE run_id = ? AND id = ?", (text, claim.run_id, claim.step_id))
            self._event(db, claim.run_id, claim.step_id, "step_done")
            self._move_on(db, self._run(db, claim.run_id))
            return True

    def fail(self, claim: Claim, error: str) -> bool:
        """Record a failure. The step is tried again after a pause that doubles each time, until its attempts run out."""
        with self._tx() as db:
            row = self._still_mine(db, claim)
            if not row:
                return False
            run = self._run(db, claim.run_id)
            step = self._definition(db, run["workflow"], run["version"])[claim.step_id]
            if row["attempts"] >= step["max_attempts"] or run["status"] != "running":
                self._fail_for_good(db, claim.run_id, claim.step_id, error)
                return True
            pause = min(step["backoff_seconds"] * 2 ** (row["attempts"] - 1), 3600)
            db.execute("UPDATE steps SET status = 'ready', run_after = ?, error = ?, worker = NULL, lease_until = NULL WHERE run_id = ? AND id = ?",
                       (self.clock() + pause, error[:2000], claim.run_id, claim.step_id))
            self._event(db, claim.run_id, claim.step_id, "step_will_retry", f"in {pause:g} s: {error}")
            return True

    def _fail_for_good(self, db, run_id: str, step_id: str, error: str) -> None:
        db.execute("UPDATE steps SET status = 'failed', error = ?, worker = NULL, lease_until = NULL WHERE run_id = ? AND id = ?", (error[:2000], run_id, step_id))
        db.execute("UPDATE steps SET status = 'cancelled' WHERE run_id = ? AND status IN ('waiting', 'ready')", (run_id,))
        self._event(db, run_id, step_id, "step_failed", error)
        if db.execute("UPDATE runs SET status = 'failed', finished_at = ? WHERE id = ? AND status = 'running'", (self.clock(), run_id)).rowcount:
            self._event(db, run_id, None, "run_failed")

    def _move_on(self, db, run: sqlite3.Row) -> None:
        """Open every step whose needs are met, and finish the run when nothing is left."""
        now, state = self.clock(), {r["id"]: r["status"] for r in db.execute("SELECT id, status FROM steps WHERE run_id = ?", (run["id"],))}
        for step in self._definition(db, run["workflow"], run["version"]).values():
            if state[step["id"]] == "waiting" and all(state[n] == "done" for n in step["needs"]):
                db.execute("UPDATE steps SET status = 'ready', run_after = ? WHERE run_id = ? AND id = ?", (now + step["delay_seconds"], run["id"], step["id"]))
        if all(s == "done" for s in state.values()):
            db.execute("UPDATE runs SET status = 'done', finished_at = ? WHERE id = ?", (now, run["id"]))
            self._event(db, run["id"], None, "run_done")
