"""Numbers for keeping an eye on things, and clearing out old runs."""
from __future__ import annotations

from .database import Database

FINISHED = ("done", "failed", "cancelled", "undone", "undo_failed")


class Housekeeping(Database):
    def stats(self) -> dict:
        now = self.clock()
        with self._tx(write=False) as db:
            runs = {r["status"]: r["n"] for r in db.execute("SELECT status, COUNT(*) AS n FROM runs GROUP BY status")}
            due = db.execute("""SELECT COUNT(*) AS n, MIN(s.run_after) AS oldest FROM steps s JOIN runs r ON r.id = s.run_id
                                WHERE s.status = 'ready' AND s.run_after <= ? AND r.status IN ('running', 'undoing')""", (now,)).fetchone()
            busy = db.execute("SELECT COUNT(*) AS n, COUNT(DISTINCT worker) AS workers FROM steps WHERE status = 'running' AND lease_until > ?", (now,)).fetchone()
        return {"runs": runs, "steps_waiting_for_a_worker": due["n"], "longest_wait_seconds": round(now - due["oldest"], 1) if due["n"] else 0,
                "steps_running": busy["n"], "busy_workers": busy["workers"]}

    def cleanup(self, older_than_days: float, include_problems: bool = False) -> int:
        """Delete old finished runs for good. Runs that went wrong are kept unless asked for."""
        if older_than_days < 0:
            raise ValueError("the number of days cannot be negative")
        statuses = FINISHED if include_problems else ("done", "cancelled", "undone")
        marks = ",".join("?" * len(statuses))
        with self._tx() as db:
            ids = [r["id"] for r in db.execute(f"SELECT id FROM runs WHERE status IN ({marks}) AND finished_at <= ?", (*statuses, self.clock() - older_than_days * 86400))]
            for run_id in ids:
                db.execute("DELETE FROM events WHERE run_id = ?", (run_id,))
                db.execute("DELETE FROM steps WHERE run_id = ?", (run_id,))
                db.execute("DELETE FROM runs WHERE id = ?", (run_id,))
        return len(ids)
