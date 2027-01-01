"""The command line."""
import logging

import pytest

from conftest import ROOT
from helpers import do
from workflow_engine import Engine
from workflow_engine.cli import main


@pytest.fixture
def run(tmp_path, capsys):
    def command(*arguments):
        code = main(["--db", str(tmp_path / "engine.db"), *arguments])
        return code, capsys.readouterr().out
    yield command
    logging.getLogger().handlers.clear()


def test_a_run_from_start_to_finish(run, tmp_path):
    order = str(ROOT / "examples/order.json")
    assert run("check", order) == (0, f"{order} is valid: order, 7 steps\n")
    assert run("add", order) == (0, "order is saved as version 1\n")
    _, run_id = run("start", "order", "--input", '{"item": "lamp", "price": 5}', "--key", "one")
    assert run("start", "order", "--input", '{"item": "lamp", "price": 5}', "--key", "one")[1] == run_id
    assert "running" in run("runs")[1] and "check" in run("show", run_id.strip())[1]
    assert run("cancel", run_id.strip())[0] == 0 and "undone" in run("runs")[1]
    assert '"undone": 1' in run("stats")[1] and run("cleanup", "--days", "0")[1] == "1 old runs deleted\n"


def test_schedules_and_keys(run, tmp_path):
    run("add", str(ROOT / "examples/order.json"))
    assert "will first run at" in run("schedule", "add", "nightly", "order", "@daily")[1]
    assert "nightly" in run("schedule", "list")[1] and run("schedule", "remove", "nightly")[0] == 0
    key = run("key", "add", "me", "--role", "viewer")[1].split()[0]
    assert Engine(tmp_path / "engine.db").role_for(key) == "viewer"
    assert "me" in run("key", "list")[1] and run("key", "remove", "me")[0] == 0


@pytest.mark.parametrize("arguments, message", [
    (["show", "ghost"], "there is no run 'ghost'"),
    (["start", "order", "--input", "{"], "the input is not valid JSON"),
    (["check", "missing.json"], "missing.json"),
    (["schedule", "add", "x", "order", "nonsense"], "five parts"),
    (["serve", "--host", "0.0.0.0"], "make a key first"),
])
def test_mistakes_get_one_clear_line(run, arguments, message):
    code, text = run(*arguments)
    assert code == 1 and text.startswith("Problem: ") and message in text
