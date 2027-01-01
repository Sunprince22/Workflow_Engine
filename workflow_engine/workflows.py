"""Saving workflows and their versions."""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from .database import Database
from .definition import validate
from .errors import NotFound


class Workflows(Database):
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
        """The newest version of every workflow."""
        with self._tx(write=False) as db:
            rows = db.execute("SELECT name, MAX(version) AS version, definition FROM workflows GROUP BY name ORDER BY name").fetchall()
        return [{**json.loads(r["definition"]), "version": r["version"]} for r in rows]

    def _latest_version(self, db: sqlite3.Connection, name: str) -> int:
        row = db.execute("SELECT MAX(version) AS version FROM workflows WHERE name = ?", (name,)).fetchone()
        if row["version"] is None:
            raise NotFound(f"there is no workflow called '{name}'")
        return row["version"]

    def _definition(self, db: sqlite3.Connection, name: str, version: int) -> dict:
        row = db.execute("SELECT definition FROM workflows WHERE name = ? AND version = ?", (name, version)).fetchone()
        return json.loads(row["definition"])
