"""What happens next: opening steps, skipping them, failing a run, and undoing finished work."""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from .definition import in_order
from .errors import NotFound
from .expressions import SKIPPED, condition_met
from .workflows import Workflows


class Progress(Workflows):
    def _run(self, db: sqlite3.Connection, run_id: str) -> sqlite3.Row:
        row = db.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if not row:
            raise NotFound(f"there is no run '{run_id}'")
        return row

    def _outputs(self, db: sqlite3.Connection, run_id: str) -> dict[str, Any]:
        rows = db.execute("SELECT id, status, output FROM steps WHERE run_id = ? AND undo_of IS NULL AND status IN ('done', 'skipped')", (run_id,))
        return {r["id"]: SKIPPED if r["status"] == "skipped" else json.loads(r["output"]) for r in rows}

    def _finish(self, db: sqlite3.Connection, run_id: str, status: str) -> None:
        db.execute("UPDATE runs SET status = ?, finished_at = ? WHERE id = ?", (status, self.clock(), run_id))
        self._event(db, run_id, None, f"run_{status}")

    def _after_step(self, db: sqlite3.Connection, run_id: str) -> None:
        """Called whenever a step ends."""
        run = self._run(db, run_id)
        if run["status"] == "running":
            self._open_steps(db, run)
        elif run["status"] == "undoing":
            self._undo_next(db, run)

    def _open_steps(self, db: sqlite3.Connection, run: sqlite3.Row) -> None:
        """Open every step whose needs are met, skip the ones whose condition says no, and finish the run when nothing is left."""
        definition = self._definition(db, run["workflow"], run["version"])
        state = {r["id"]: r["status"] for r in db.execute("SELECT id, status FROM steps WHERE run_id = ? AND undo_of IS NULL", (run["id"],))}
        outputs = self._outputs(db, run["id"]) if any("when" in s for s in definition["steps"]) else {}
        for step in in_order(definition["steps"]):  # in order, so a skipped step is settled before the steps that follow it
            if state[step["id"]] != "waiting" or not all(state[n] in ("done", "skipped") for n in step["needs"]):
                continue
            why = "every step before it was skipped" if step["needs"] and all(state[n] == "skipped" for n in step["needs"]) else None
            if why is None and "when" in step:
                try:
                    why = None if condition_met(step["when"], json.loads(run["input"]), outputs) else "its condition was not met"
                except (KeyError, ValueError) as problem:
                    self._give_up(db, run["id"], step["id"], str(problem.args[0]))
                    return
            if why:
                state[step["id"]], outputs[step["id"]] = "skipped", SKIPPED
                db.execute("UPDATE steps SET status = 'skipped' WHERE run_id = ? AND id = ?", (run["id"], step["id"]))
                self._event(db, run["id"], step["id"], "step_skipped", why)
            else:
                state[step["id"]] = "ready"
                db.execute("UPDATE steps SET status = 'ready', run_after = ? WHERE run_id = ? AND id = ?", (self.clock() + step["delay_seconds"], run["id"], step["id"]))
        if all(s in ("done", "skipped") for s in state.values()):
            self._finish(db, run["id"], "done")

    def _give_up(self, db: sqlite3.Connection, run_id: str, step_id: str, error: str) -> None:
        """A step has failed for the last time."""
        db.execute("UPDATE steps SET status = 'failed', error = ?, worker = NULL, lease_until = NULL WHERE run_id = ? AND id = ?", (error[:2000], run_id, step_id))
        self._event(db, run_id, step_id, "step_failed", error)
        run = self._run(db, run_id)
        if run["status"] == "undoing":
            if db.execute("SELECT undo_of FROM steps WHERE run_id = ? AND id = ?", (run_id, step_id)).fetchone()["undo_of"]:
                self._finish(db, run_id, "undo_failed")  # a person has to look at this one
            else:
                self._undo_next(db, run)
        elif run["status"] == "running":
            self._stop(db, run, "failed")

    def _stop(self, db: sqlite3.Connection, run: sqlite3.Row, status: str) -> None:
        """End a run early. Workflows marked on_failure: undo take back what they did first."""
        db.execute("UPDATE steps SET status = 'cancelled' WHERE run_id = ? AND status IN ('waiting', 'ready')", (run["id"],))
        if self._definition(db, run["workflow"], run["version"]).get("on_failure") != "undo":
            self._finish(db, run["id"], status)
            return
        db.execute("UPDATE runs SET status = 'undoing' WHERE id = ?", (run["id"],))
        self._event(db, run["id"], None, "run_undoing", f"the run was {status}")
        self._undo_next(db, run)

    def _undo_next(self, db: sqlite3.Connection, run: sqlite3.Row) -> None:
        """Undo one step at a time, last one first. Steps still being worked on are left to end before anything is undone."""
        rows = {r["id"]: r for r in db.execute("SELECT id, task, status, token, undo_of FROM steps WHERE run_id = ?", (run["id"],))}
        if any(r["status"] == "running" or (r["undo_of"] and r["status"] == "ready") for r in rows.values()):
            return
        for step in reversed(in_order(self._definition(db, run["workflow"], run["version"])["steps"])):
            # A step that failed or lost its worker may still have done its work, so anything that ever started is undone.
            if "undo" in step and rows[step["id"]]["token"] > 0 and f"{step['id']}:undo" not in rows:
                db.execute("INSERT INTO steps (run_id, id, task, status, run_after, undo_of) VALUES (?, ?, ?, 'ready', ?, ?)",
                           (run["id"], f"{step['id']}:undo", step["undo"], self.clock(), step["id"]))
                return
        self._finish(db, run["id"], "undone")
