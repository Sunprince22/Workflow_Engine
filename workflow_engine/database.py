"""Opening the database, keeping its tables up to date, and all-or-nothing changes."""
from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterator

PATIENCE = 15  # seconds to wait for another program that is using the database
MIGRATIONS = sorted((Path(__file__).parent / "migrations").glob("*.sql"))


class Database:
    def __init__(self, path: str | Path, clock: Callable[[], float] = time.time):
        self.path, self.clock = str(path), clock
        self._mine = threading.local()
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._migrate()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=PATIENCE, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def _migrate(self) -> None:
        """Bring the tables up to date. Safe when several programs start at the same moment."""
        db = self._connect()
        try:
            self._use_wal(db)
            db.execute("PRAGMA foreign_keys = OFF")  # tables are rebuilt below; every link is checked before saving
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > len(MIGRATIONS):
                raise RuntimeError("this database was made by a newer version of the engine")
            for number, file in enumerate(MIGRATIONS[version:], version + 1):
                for statement in file.read_text(encoding="utf-8").split(";"):
                    db.execute(statement)
                db.execute(f"PRAGMA user_version = {number}")
            if version < len(MIGRATIONS) and db.execute("PRAGMA foreign_key_check").fetchone():
                raise RuntimeError("the database has broken links, so it was left as it was")
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    def _use_wal(self, db: sqlite3.Connection) -> None:
        """Let people read while someone writes. SQLite does not wait its turn for this one change, so we do it here."""
        end = time.monotonic() + PATIENCE
        while True:
            try:
                db.execute("PRAGMA journal_mode = WAL")
                return
            except sqlite3.OperationalError as problem:
                if "locked" not in str(problem) or time.monotonic() > end:
                    raise
                time.sleep(0.02)

    @contextmanager
    def _tx(self, write: bool = True) -> Iterator[sqlite3.Connection]:
        """One all-or-nothing change. Writers take turns, which is what stops two workers taking the same step.

        Each thread keeps its connection open, because opening one for every small change is slow."""
        db = getattr(self._mine, "db", None)
        if db is None:
            db = self._mine.db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise

    def _event(self, db: sqlite3.Connection, run_id: str, step_id: str | None, kind: str, detail: str = "") -> None:
        db.execute("INSERT INTO events (run_id, step_id, type, detail, at) VALUES (?, ?, ?, ?, ?)", (run_id, step_id, kind, detail[:2000], self.clock()))
