"""Upgrading old databases."""
import sqlite3
import threading
from contextlib import closing

import pytest

from helpers import do
from workflow_engine import Engine
from workflow_engine.database import MIGRATIONS


def first_version(path):
    """A database as version 0.1 left it, with one run halfway through."""
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(MIGRATIONS[0].read_text(encoding="utf-8"))
        steps = ",".join('{"id": "%s", "task": "t", "needs": %s, "input": {}, "max_attempts": 3, "backoff_seconds": 1.0, "timeout_seconds": 300.0, "delay_seconds": 0.0}' % s for s in (("a", "[]"), ("b", '["a"]')))
        db.execute("INSERT INTO workflows VALUES ('flow', 1, ?, 1)", ('{"name": "flow", "steps": [%s]}' % steps,))
        db.execute("INSERT INTO runs (id, workflow, version, input, status, created_at) VALUES ('old', 'flow', 1, '{}', 'running', 1)")
        db.execute("INSERT INTO steps (run_id, id, task, status, output) VALUES ('old', 'a', 't', 'done', '5'), ('old', 'b', 't', 'ready', NULL)")
        db.execute("INSERT INTO events (run_id, type, at) VALUES ('old', 'run_started', 1)")


def test_an_old_database_is_upgraded_and_its_run_carries_on(tmp_path):
    first_version(tmp_path / "old.db")
    engine = Engine(tmp_path / "old.db")
    assert do(engine).step_id == "b"
    run = engine.run("old")
    assert run["status"] == "done" and run["steps"][0]["output"] == 5 and run["events"][0]["type"] == "run_started"


def test_many_programs_can_open_an_old_database_at_once(tmp_path):
    first_version(tmp_path / "old.db")
    problems = []

    def open_it():
        try:
            Engine(tmp_path / "old.db")
        except Exception as problem:
            problems.append(problem)

    openers = [threading.Thread(target=open_it) for _ in range(6)]
    [t.start() for t in openers], [t.join() for t in openers]
    assert not problems and Engine(tmp_path / "old.db").run("old")["steps"][0]["output"] == 5


def test_a_database_from_the_future_is_left_alone(tmp_path):
    with closing(sqlite3.connect(tmp_path / "new.db")) as db:
        db.execute("PRAGMA user_version = 999")
    with pytest.raises(RuntimeError, match="newer version"):
        Engine(tmp_path / "new.db")
