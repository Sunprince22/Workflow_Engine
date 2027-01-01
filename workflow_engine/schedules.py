"""Workflows that start by themselves."""
from __future__ import annotations

import json
from typing import Any

from .cron import next_after
from .definition import check_name
from .errors import Conflict, NotFound
from .runs import Runs


class Schedules(Runs):
    def add_schedule(self, name: str, workflow: str, cron: str, run_input: Any = None) -> dict:
        check_name(name, "a schedule")
        next_at = next_after(cron, self.clock())
        with self._tx() as db:
            self._latest_version(db, workflow)
            if db.execute("SELECT 1 FROM schedules WHERE name = ?", (name,)).fetchone():
                raise Conflict(f"there is already a schedule called '{name}'")
            db.execute("INSERT INTO schedules (name, workflow, cron, input, next_at, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                       (name, workflow, cron, json.dumps({} if run_input is None else run_input), next_at, self.clock()))
        return {"name": name, "next_at": next_at}

    def schedules(self) -> list[dict]:
        with self._tx(write=False) as db:
            rows = db.execute("SELECT * FROM schedules ORDER BY name").fetchall()
        return [{**dict(r), "input": json.loads(r["input"])} for r in rows]

    def remove_schedule(self, name: str) -> None:
        with self._tx() as db:
            if not db.execute("DELETE FROM schedules WHERE name = ?", (name,)).rowcount:
                raise NotFound(f"there is no schedule called '{name}'")

    def run_due_schedules(self) -> list[str]:
        """Start everything that is due. Every worker calls this; starting the run and moving the clock on happen together,
        so each time is used once. After a long stop, a schedule runs once, not once for every time it missed."""
        now = self.clock()
        with self._tx(write=False) as db:
            if not db.execute("SELECT 1 FROM schedules WHERE next_at <= ? LIMIT 1", (now,)).fetchone():
                return []
        started = []
        with self._tx() as db:
            for row in db.execute("SELECT * FROM schedules WHERE next_at <= ? ORDER BY next_at", (now,)).fetchall():
                run_id = self._start(db, row["workflow"], row["input"], by=f", by schedule {row['name']}")
                db.execute("UPDATE schedules SET next_at = ?, last_run = ? WHERE name = ?", (next_after(row["cron"], now), run_id, row["name"]))
                started.append(run_id)
        return started
