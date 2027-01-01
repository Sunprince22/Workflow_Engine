"""Slower tests that start real worker programs, and kill them."""
import json
import os
import subprocess
import sys
from collections import Counter

import pytest

from conftest import ROOT
from helpers import flow, step
from workflow_engine import Engine


def test_many_real_processes_never_do_the_same_step_twice(tmp_path):
    engine = Engine(tmp_path / "engine.db")
    engine.register(flow(*[step(f"s{i}") for i in range(20)], *[step(f"e{i}", f"s{i}") for i in range(20)]))
    runs = [engine.start("flow") for _ in range(5)]
    code = ("import sys,json\nfrom workflow_engine import Engine, Worker\ndone=[]\n"
            "w=Worker(Engine(sys.argv[1]),{'t':lambda d,c:done.append(c.key)},lease_seconds=60)\n"
            "import time\nidle=0\nwhile idle<10:\n  idle=0 if w.run_once() else idle+1\n  if idle: time.sleep(.05)\nprint(json.dumps(done))")
    workers = [subprocess.Popen([sys.executable, "-c", code, engine.path], cwd=ROOT, stdout=subprocess.PIPE, text=True) for _ in range(4)]
    done = Counter(key for w in workers for key in json.loads(w.communicate(timeout=90)[0]))
    assert len(done) == 200 and set(done.values()) == {1}
    assert all(engine.run(r)["status"] == "done" for r in runs)


@pytest.mark.parametrize("extra, expected", [([], ["worker lost", "charged 1 time"]), (["--refund"], ["run undone", "refunded: 1", "on the shelf: 0"])])
def test_the_demos_work(extra, expected):
    result = subprocess.run([sys.executable, "-m", "workflow_engine", "demo", *extra], cwd=ROOT, capture_output=True, text=True, timeout=90, env={**os.environ, "DEMO_PACE": "0.3"})
    assert result.returncode == 0, result.stdout + result.stderr
    assert all(text in result.stdout for text in expected)
