"""The Rust worker against a real engine. Build it first: cargo build --manifest-path runner/Cargo.toml"""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

import pytest

from conftest import ROOT
from workflow_engine import Engine

PROGRAM = ROOT / "runner/target/debug" / ("workflow-runner.exe" if os.name == "nt" else "workflow-runner")
if not PROGRAM.exists() and not os.environ.get("RUNNER_REQUIRED"):
    pytest.skip("the Rust worker has not been built", allow_module_level=True)

# Starts a helper that keeps writing to a file, and then waits forever. If the helper is not stopped, the file keeps growing.
STUCK = """import json, subprocess, sys, time
path = json.load(sys.stdin)["path"]
subprocess.Popen([sys.executable, "-c", "import sys, time\\nwhile True:\\n  open(sys.argv[1], 'a').write('x'); time.sleep(.03)", path])
time.sleep(600)"""
ECHO = """import json, os, sys
json.dump({"got": json.load(sys.stdin.buffer), "key": os.environ["WORKFLOW_KEY"], "secret": "WORKFLOW_API_KEY" in os.environ}, sys.stdout)"""
COMMANDS = {
    "echo": ECHO,
    "broken": "import sys; sys.exit('it went wrong')",
    "not_json": "print('hello')",
    "silent": "",
    "too_much": "print('1' * 1_500_000)",
    "slow": "import time; time.sleep(2.5); print(1)",
    "stuck": STUCK,
}


def wait_for(check, seconds=20):
    end = time.monotonic() + seconds
    while not (found := check()):
        assert time.monotonic() < end, "gave up waiting"
        time.sleep(0.05)
    return found


class Setup:
    """A real engine on a free port, with Rust workers that can do the commands above."""

    def __init__(self, folder):
        self.folder, self.programs = folder, []
        self.engine = Engine(folder / "engine.db")
        self.key = self.engine.add_key("runner", "worker")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.address = f"http://127.0.0.1:{s.getsockname()[1]}"
        self.server = self.open([sys.executable, "-m", "workflow_engine", "--db", self.engine.path, "serve", "--port", self.address.rsplit(":", 1)[1]])
        wait_for(self.is_up)
        for name in COMMANDS:
            self.engine.register({"name": name, "steps": [{"id": "a", "task": name, "input": "${input}", "max_attempts": 1, "timeout_seconds": 1.5 if name == "stuck" else 30}]})
        self.engine.register({"name": "stuck_for_long", "steps": [{"id": "a", "task": "stuck", "input": "${input}", "max_attempts": 1}]})

    def open(self, command, **more):
        self.programs.append(subprocess.Popen(command, cwd=ROOT, **more))
        return self.programs[-1]

    def is_up(self):
        try:
            return urllib.request.urlopen(f"{self.address}/api/health", timeout=1).status == 200
        except OSError:
            return False

    def runner(self, key=None, **more):
        settings = self.folder / f"runner{len(self.programs)}.json"
        settings.write_text(json.dumps({"engine": self.address, "slots": 8, "lease_seconds": 1, "tasks": {n: {"command": [sys.executable, "-c", c]} for n, c in COMMANDS.items()}}))
        return self.open([str(PROGRAM), str(settings)], env={**os.environ, "WORKFLOW_API_KEY": key or self.key}, **more)

    def step(self, run_id):
        return self.engine.run(run_id)["steps"][0]

    def result(self, run_id):
        wait_for(lambda: self.engine.run(run_id)["finished_at"])
        return self.step(run_id)

    def start_stuck(self, name, workflow="stuck"):
        path = self.folder / name
        run_id = self.engine.start(workflow, {"path": str(path)})
        wait_for(lambda: path.exists() and path.stat().st_size > 3)
        return run_id, path


@pytest.fixture
def setup(tmp_path):
    made = Setup(tmp_path)
    yield made
    for program in reversed(made.programs):
        program.kill()
        program.wait()


def stopped_growing(path):
    time.sleep(0.3)
    before = path.stat().st_size
    time.sleep(0.5)
    return path.stat().st_size == before


def test_results_and_mistakes(setup):
    setup.runner()
    runs = {name: setup.engine.start(name, {"text": "héllo"}) for name in COMMANDS if name != "stuck"}
    steps = {name: setup.result(run_id) for name, run_id in runs.items()}
    assert steps["echo"]["output"] == {"got": {"text": "héllo"}, "key": f"{runs['echo']}:a", "secret": False}
    assert "it went wrong" in steps["broken"]["error"] and "not valid JSON" in steps["not_json"]["error"] and "bigger than" in steps["too_much"]["error"]
    assert steps["silent"]["status"] == "done" and steps["silent"]["output"] is None
    assert steps["slow"]["output"] == 1 and steps["slow"]["attempts"] == 1, "a step longer than the lease must be kept, not lost"


def test_a_stuck_command_is_stopped_with_everything_it_started(setup):
    setup.runner()
    run_id, path = setup.start_stuck("timed_out")
    assert "ran longer than 1.5 seconds" in setup.result(run_id)["error"] and stopped_growing(path)


def test_cancelling_a_run_stops_its_command(setup):
    setup.runner()
    run_id, path = setup.start_stuck("cancelled", "stuck_for_long")
    assert not stopped_growing(path)
    setup.engine.cancel(run_id)
    time.sleep(0.7)
    assert stopped_growing(path)


def test_a_command_is_stopped_when_the_engine_cannot_be_reached(setup):
    setup.runner()
    _, path = setup.start_stuck("alone", "stuck_for_long")
    setup.server.kill()
    time.sleep(1.5)
    assert stopped_growing(path)


def test_commands_end_when_the_runner_is_stopped(setup):
    runner = setup.runner()
    _, path = setup.start_stuck("left_behind", "stuck_for_long")
    runner.terminate()
    runner.wait(timeout=10)
    assert stopped_growing(path)


def test_a_wrong_key_stops_the_runner_with_a_clear_message(setup):
    runner = setup.runner(key="wrong", stderr=subprocess.PIPE, text=True, encoding="utf-8")
    assert runner.wait(timeout=15) == 1 and "sign in with a key" in runner.stderr.read()


def test_the_example_files_work(setup):
    setup.engine.register(json.loads((ROOT / "examples/count_words.json").read_text()))
    settings = {**json.loads((ROOT / "examples/runner/runner.json").read_text()), "engine": setup.address}
    settings["tasks"]["text.count_words"]["command"][0] = sys.executable
    (setup.folder / "example.json").write_text(json.dumps(settings))
    setup.open([str(PROGRAM), str(setup.folder / "example.json")], env={**os.environ, "WORKFLOW_API_KEY": setup.key})
    assert setup.result(setup.engine.start("count_words", {"text": "one two three"}))["output"] == {"words": 3}
