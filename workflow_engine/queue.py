"""Handing steps to workers and taking back results.

Three ideas do most of the work:
  lease  A worker borrows a step for a short time and keeps renewing. If it dies, the lease runs out and the step is free again.
  token  Every time a step is handed out it gets a new number. A slow worker that comes back with an old number is ignored.
  key    Each step has one key that never changes between attempts, so a task can avoid doing outside work twice.
"""
from __future__ import annotations

import json
import sqlite3
from typing import Any, Iterable

from .expressions import resolve
from .models import Claim
from .progress import Progress

MAX_OUTPUT = 1_000_000
LONGEST_PAUSE = 3600


class Queue(Progress):
    def claim(self, worker: str, tasks: Iterable[str], lease_seconds: float = 10) -> Claim | None:
        """Hand one step to a worker, or None when there is nothing to do."""
        tasks = list(tasks)
        if not tasks:
            return None
        while True:
            with self._tx() as db:
                row = self._next_step(db, tasks)
                if not row:
                    return None
                if claim := self._hand_out(db, row, worker, lease_seconds):
                    return claim

    def _next_step(self, db: sqlite3.Connection, tasks: list[str]) -> sqlite3.Row | None:
        """The oldest step that is ready, or whose worker has gone quiet."""
        now, marks = self.clock(), ",".join("?" * len(tasks))
        return db.execute(
            f"""SELECT s.*, r.workflow, r.version, r.input AS run_input, r.status AS run_status FROM steps s JOIN runs r ON r.id = s.run_id
                WHERE r.status IN ('running', 'undoing') AND s.task IN ({marks})
                  AND ((s.status = 'ready' AND s.run_after <= ?) OR (s.status = 'running' AND s.lease_until <= ?))
                ORDER BY s.run_after, s.rowid LIMIT 1""", (*tasks, now, now)).fetchone()

    def _hand_out(self, db: sqlite3.Connection, row: sqlite3.Row, worker: str, lease_seconds: float) -> Claim | None:
        run_id, step_id, step = row["run_id"], row["id"], self._settings(db, row)
        if row["status"] == "running":
            self._event(db, run_id, step_id, "worker_lost", f"{row['worker']} stopped answering on attempt {row['attempts']}")
            if row["run_status"] == "undoing" and not row["undo_of"]:  # no point finishing this step, it is about to be undone
                db.execute("UPDATE steps SET status = 'cancelled', worker = NULL, lease_until = NULL WHERE run_id = ? AND id = ?", (run_id, step_id))
                self._after_step(db, run_id)
                return None
            if row["attempts"] >= step["max_attempts"]:
                self._give_up(db, run_id, step_id, f"the worker was lost on attempt {row['attempts']}, the last one allowed")
                return None
        try:
            step_input = self._undo_input(db, row) if row["undo_of"] else resolve(step["input"], json.loads(row["run_input"]), self._outputs(db, run_id))
        except KeyError as problem:
            self._give_up(db, run_id, step_id, str(problem.args[0]))
            return None
        attempt, token = row["attempts"] + 1, row["token"] + 1
        db.execute("UPDATE steps SET status = 'running', attempts = ?, token = ?, worker = ?, lease_until = ?, input = ? WHERE run_id = ? AND id = ?",
                   (attempt, token, worker, self.clock() + lease_seconds, json.dumps(step_input), run_id, step_id))
        self._event(db, run_id, step_id, "step_started", f"attempt {attempt} on {worker}")
        return Claim(run_id, step_id, row["task"], step_input, attempt, token, step["timeout_seconds"])

    def _settings(self, db: sqlite3.Connection, row: sqlite3.Row) -> dict:
        """An undo step follows the same retry and time rules as the step it undoes."""
        wanted = row["undo_of"] or row["id"]
        return next(s for s in self._definition(db, row["workflow"], row["version"])["steps"] if s["id"] == wanted)

    def _undo_input(self, db: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        """What an undo task is told: what the step was given, what it returned (null if unknown) and the key it used."""
        done = db.execute("SELECT input, output FROM steps WHERE run_id = ? AND id = ?", (row["run_id"], row["undo_of"])).fetchone()
        return {"input": json.loads(done["input"]), "output": json.loads(done["output"]) if done["output"] is not None else None, "key": f"{row['run_id']}:{row['undo_of']}"}

    def _still_mine(self, db: sqlite3.Connection, claim: Claim) -> sqlite3.Row | None:
        return db.execute("""SELECT s.*, r.workflow, r.version FROM steps s JOIN runs r ON r.id = s.run_id
                             WHERE s.run_id = ? AND s.id = ? AND s.status = 'running' AND s.token = ?""", (claim.run_id, claim.step_id, claim.token)).fetchone()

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
        if len(text) > MAX_OUTPUT:
            raise ValueError("the result is too big to save. Put it in a file and return the file name")
        with self._tx() as db:
            if not self._still_mine(db, claim):
                if db.execute("SELECT 1 FROM runs WHERE id = ?", (claim.run_id,)).fetchone():
                    self._event(db, claim.run_id, claim.step_id, "late_result_ignored", f"attempt {claim.attempt}")
                return False
            db.execute("UPDATE steps SET status = 'done', output = ?, error = NULL, worker = NULL, lease_until = NULL WHERE run_id = ? AND id = ?", (text, claim.run_id, claim.step_id))
            self._event(db, claim.run_id, claim.step_id, "step_done")
            self._after_step(db, claim.run_id)
            return True

    def fail(self, claim: Claim, error: str) -> bool:
        """Record a failure. The step is tried again after a pause that doubles each time, until its attempts run out."""
        with self._tx() as db:
            row = self._still_mine(db, claim)
            if not row:
                return False
            step, run = self._settings(db, row), self._run(db, claim.run_id)
            worth_retrying = run["status"] == "running" or (run["status"] == "undoing" and row["undo_of"])
            if row["attempts"] >= step["max_attempts"] or not worth_retrying:
                self._give_up(db, claim.run_id, claim.step_id, error)
                return True
            pause = min(step["backoff_seconds"] * 2 ** min(row["attempts"] - 1, 30), LONGEST_PAUSE)
            db.execute("UPDATE steps SET status = 'ready', run_after = ?, error = ?, worker = NULL, lease_until = NULL WHERE run_id = ? AND id = ?",
                       (self.clock() + pause, error[:2000], claim.run_id, claim.step_id))
            self._event(db, claim.run_id, claim.step_id, "step_will_retry", f"in {pause:g} s: {error}")
            return True
