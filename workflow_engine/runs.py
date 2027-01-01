"""Starting, watching, cancelling and carrying on runs."""
from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from .errors import Conflict
from .progress import Progress


class Runs(Progress):
    def start(self, workflow: str, run_input: Any = None, request_key: str | None = None) -> str:
        """Start a run. Sending the same request_key again returns the first run instead of starting another."""
        text = json.dumps({} if run_input is None else run_input)
        with self._tx() as db:
            if request_key and (old := db.execute("SELECT id, workflow, input FROM runs WHERE request_key = ?", (request_key,)).fetchone()):
                if (old["workflow"], old["input"]) != (workflow, text):
                    raise Conflict("this request key was already used for a different run")
                return old["id"]
            return self._start(db, workflow, text, request_key)

    def _start(self, db: sqlite3.Connection, workflow: str, input_text: str, request_key: str | None = None, by: str = "") -> str:
        version, run_id = self._latest_version(db, workflow), uuid.uuid4().hex[:12]
        db.execute("INSERT INTO runs (id, workflow, version, request_key, input, status, created_at) VALUES (?, ?, ?, ?, ?, 'running', ?)",
                   (run_id, workflow, version, request_key, input_text, self.clock()))
        for step in self._definition(db, workflow, version)["steps"]:
            db.execute("INSERT INTO steps (run_id, id, task, status) VALUES (?, ?, ?, 'waiting')", (run_id, step["id"], step["task"]))
        self._event(db, run_id, None, "run_started", f"{workflow} version {version}{by}")
        self._open_steps(db, self._run(db, run_id))
        return run_id

    def runs(self, limit: int = 50, status: str | None = None, workflow: str | None = None) -> list[dict]:
        with self._tx(write=False) as db:
            rows = db.execute("""SELECT id, workflow, version, status, created_at, finished_at FROM runs
                                 WHERE (?1 IS NULL OR status = ?1) AND (?2 IS NULL OR workflow = ?2)
                                 ORDER BY created_at DESC, rowid DESC LIMIT ?3""", (status, workflow, limit)).fetchall()
        return [dict(r) for r in rows]

    def run(self, run_id: str) -> dict:
        """Everything about one run, for a screen or a person."""
        with self._tx(write=False) as db:
            run = dict(self._run(db, run_id))
            settings = {s["id"]: s for s in self._definition(db, run["workflow"], run["version"])["steps"]}
            steps = [dict(r) for r in db.execute("SELECT * FROM steps WHERE run_id = ? ORDER BY rowid", (run_id,))]
            events = [dict(r) for r in db.execute("SELECT id, step_id, type, detail, at FROM events WHERE run_id = ? ORDER BY id", (run_id,))]
        for step in steps:
            step["needs"] = [step["undo_of"]] if step["undo_of"] else settings[step["id"]]["needs"]
            step["max_attempts"] = settings[step["undo_of"] or step["id"]]["max_attempts"]
            for field in ("input", "output"):
                step[field] = json.loads(step[field]) if step[field] is not None else None
        run["input"] = json.loads(run["input"])
        return {**run, "steps": steps, "events": events}

    def cancel(self, run_id: str) -> None:
        """Stop a run. A workflow marked on_failure: undo also takes back what it already did."""
        with self._tx() as db:
            run = self._run(db, run_id)
            if run["status"] != "running":
                raise Conflict("only a running run can be cancelled")
            if self._definition(db, run["workflow"], run["version"]).get("on_failure") != "undo":
                db.execute("UPDATE steps SET status = 'cancelled', worker = NULL, lease_until = NULL WHERE run_id = ? AND status = 'running'", (run_id,))
            self._stop(db, run, "cancelled")

    def retry(self, run_id: str) -> None:
        """Carry on from where a run stopped. Finished steps are not done again."""
        with self._tx() as db:
            run = self._run(db, run_id)
            if run["status"] not in ("failed", "undo_failed"):
                raise Conflict("only a failed run can be retried")
            undoing = run["status"] == "undo_failed"
            if undoing:
                db.execute("UPDATE steps SET status = 'ready', attempts = 0, run_after = ?, error = NULL WHERE run_id = ? AND status = 'failed' AND undo_of IS NOT NULL", (self.clock(), run_id))
            else:
                db.execute("UPDATE steps SET status = 'waiting', attempts = 0, error = NULL WHERE run_id = ? AND status IN ('failed', 'cancelled')", (run_id,))
            db.execute("UPDATE runs SET status = ?, finished_at = NULL WHERE id = ?", ("undoing" if undoing else "running", run_id))
            self._event(db, run_id, None, "run_retried")
            self._after_step(db, run_id)
