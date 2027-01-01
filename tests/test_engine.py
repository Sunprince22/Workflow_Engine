import json
import os
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path

import pytest

from workflow_engine import Conflict, DefinitionError, Engine, NotFound, Worker, validate

ROOT = Path(__file__).parent.parent


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def engine(tmp_path, clock):
    return Engine(tmp_path / "engine.db", clock)


def flow(*steps, name="flow"):
    return {"name": name, "steps": list(steps)}


def step(id, *needs, **more):
    return {"id": id, "task": "t", "needs": list(needs), **more}


def begin(engine, *steps, run_input=None):
    engine.register(flow(*steps))
    return engine.start("flow", run_input)


def states(engine, run_id):
    return {s["id"]: s["status"] for s in engine.run(run_id)["steps"]}


def event_types(engine, run_id):
    return [e["type"] for e in engine.run(run_id)["events"]]


@pytest.mark.parametrize("bad, message", [
    ({"name": "x", "steps": []}, "between 1 and 500"),
    ({"name": "bad name", "steps": [step("a")]}, "needs a name"),
    (flow(step("a"), step("a")), "appears twice"),
    (flow(step("a", "ghost")), "does not exist"),
    (flow(step("a", "b"), step("b", "a")), "in a loop"),
    (flow(step("a", "a")), "in a loop"),
    (flow(step("a", max_attempts=0)), "max_attempts"),
    (flow(step("a", max_attempts=True)), "max_attempts"),
    (flow(step("a", backoff_seconds=float("nan"))), "backoff_seconds"),
    (flow(step("a", colour="red")), "unknown settings"),
    (flow(step("a"), step("b", input="${steps.a.output}")), "does not wait for it"),
    (flow(step("a", input="${oops}")), "not a valid reference"),
])
def test_bad_workflows_are_refused_with_a_reason(bad, message):
    with pytest.raises(DefinitionError, match=message):
        validate(bad)


def test_steps_run_in_order_and_side_by_side(engine):
    run_id = begin(engine, step("a"), step("b", "a"), step("c", "a"), step("d", "b", "c"))
    a = engine.claim("w1", ["t"])
    assert a.step_id == "a" and engine.claim("w2", ["t"]) is None
    engine.complete(a)
    b, c = engine.claim("w1", ["t"]), engine.claim("w2", ["t"])
    assert {b.step_id, c.step_id} == {"b", "c"}
    engine.complete(b)
    assert engine.claim("w1", ["t"]) is None
    engine.complete(c)
    engine.complete(engine.claim("w1", ["t"]))
    assert engine.run(run_id)["status"] == "done"


def test_outputs_flow_into_later_steps(engine):
    begin(engine, step("a"), step("b", "a", input={"n": "${steps.a.output.deep.n}", "who": ["${input.who}"], "fixed": 1}), run_input={"who": "Asha"})
    engine.complete(engine.claim("w", ["t"]), {"deep": {"n": 7}})
    assert engine.claim("w", ["t"]).input == {"n": 7, "who": ["Asha"], "fixed": 1}


def test_a_missing_value_fails_the_run_with_a_clear_reason(engine):
    run_id = begin(engine, step("a", input="${input.nothing}"))
    assert engine.claim("w", ["t"]) is None
    assert engine.run(run_id)["status"] == "failed" and "has no value" in engine.run(run_id)["steps"][0]["error"]


def test_retries_wait_longer_each_time_and_then_stop(engine, clock):
    run_id = begin(engine, step("a", max_attempts=3, backoff_seconds=10), step("b", "a"))
    for pause in (10, 20):
        engine.fail(engine.claim("w", ["t"]), "no luck")
        clock.now += pause - 1
        assert engine.claim("w", ["t"]) is None
        clock.now += 1
    engine.fail(engine.claim("w", ["t"]), "no luck")
    assert states(engine, run_id) == {"a": "failed", "b": "cancelled"} and engine.run(run_id)["status"] == "failed"


def test_a_lost_worker_is_replaced_and_its_late_result_is_ignored(engine, clock):
    run_id = begin(engine, step("a"))
    old = engine.claim("old", ["t"], lease_seconds=10)
    clock.now += 9
    assert engine.claim("new", ["t"]) is None
    clock.now += 1
    new = engine.claim("new", ["t"])
    assert new.attempt == 2 and new.key == old.key
    assert not engine.heartbeat(old) and not engine.complete(old, "old") and not engine.fail(old, "old")
    assert engine.complete(new, "new")
    assert engine.run(run_id)["steps"][0]["output"] == "new"
    assert {"worker_lost", "late_result_ignored"} <= set(event_types(engine, run_id))


def test_a_heartbeat_keeps_the_step(engine, clock):
    begin(engine, step("a"))
    claim = engine.claim("w", ["t"], lease_seconds=10)
    for _ in range(5):
        clock.now += 8
        assert engine.heartbeat(claim, 10)
        assert engine.claim("other", ["t"]) is None


def test_a_step_that_keeps_killing_workers_is_given_up_on(engine, clock):
    run_id = begin(engine, step("a", max_attempts=2))
    for _ in range(2):
        assert engine.claim("w", ["t"], lease_seconds=1)
        clock.now += 1
    assert engine.claim("w", ["t"]) is None
    assert engine.run(run_id)["status"] == "failed"


def test_a_delay_is_saved_and_does_not_hold_a_worker(engine, clock):
    begin(engine, step("a"), step("b", "a", delay_seconds=3600))
    engine.complete(engine.claim("w", ["t"]))
    assert Engine(engine.path, clock).claim("w", ["t"]) is None
    clock.now += 3600
    assert Engine(engine.path, clock).claim("w", ["t"]).step_id == "b"


def test_a_running_run_keeps_its_own_version(engine):
    old_run = begin(engine, step("a"), step("b", "a"))
    assert engine.register(flow(step("a"), step("b", "a")))["version"] == 1
    assert engine.register(flow(step("a"), step("c", "a")))["version"] == 2
    new_run = engine.start("flow")
    for _ in range(4):
        engine.complete(engine.claim("w", ["t"]))
    assert list(states(engine, old_run)) == ["a", "b"] and list(states(engine, new_run)) == ["a", "c"]
    assert engine.run(old_run)["status"] == engine.run(new_run)["status"] == "done"


def test_the_same_request_starts_only_one_run(engine):
    engine.register(flow(step("a")))
    first = engine.start("flow", {"n": 1}, "order-1")
    assert engine.start("flow", {"n": 1}, "order-1") == first and len(engine.runs()) == 1
    with pytest.raises(Conflict):
        engine.start("flow", {"n": 2}, "order-1")
    with pytest.raises(NotFound):
        engine.start("nothing")


def test_cancel_stops_everything_including_work_in_progress(engine):
    run_id = begin(engine, step("a"), step("b", "a"))
    claim = engine.claim("w", ["t"])
    engine.cancel(run_id)
    assert not engine.complete(claim) and engine.claim("w", ["t"]) is None
    assert set(states(engine, run_id).values()) == {"cancelled"}
    with pytest.raises(Conflict):
        engine.cancel(run_id)


def test_retry_carries_on_without_repeating_finished_steps(engine):
    run_id = begin(engine, step("a"), step("b", "a", max_attempts=1), step("c", "b"))
    engine.complete(engine.claim("w", ["t"]))
    failed = engine.claim("w", ["t"])
    engine.fail(failed, "broken")
    engine.retry(run_id)
    assert not engine.complete(failed, "stale")
    for expected in ("b", "c"):
        claim = engine.claim("w", ["t"])
        assert claim.step_id == expected
        engine.complete(claim)
    assert engine.run(run_id)["status"] == "done"


def test_work_in_progress_survives_a_failure_next_to_it(engine):
    run_id = begin(engine, step("a", max_attempts=1), step("b"), step("c", "a", "b"))
    a, b = engine.claim("w1", ["t"]), engine.claim("w2", ["t"])
    engine.fail(a, "broken")
    assert engine.complete(b, "kept")
    engine.retry(run_id)
    assert states(engine, run_id) == {"a": "ready", "b": "done", "c": "waiting"}


def test_workers_only_take_tasks_they_know(engine):
    begin(engine, step("a"))
    assert engine.claim("w", ["something-else"]) is None and engine.claim("w", []) is None


def test_a_worker_reports_errors_and_results_it_cannot_save(tmp_path):
    engine = Engine(tmp_path / "e.db")
    engine.register({"name": "flow", "steps": [{"id": "boom", "task": "boom", "max_attempts": 1}]})
    engine.register({"name": "odd", "steps": [{"id": "odd", "task": "odd", "max_attempts": 1}]})
    one, two = engine.start("flow"), engine.start("odd")
    worker = Worker(engine, {"boom": lambda data, ctx: 1 / 0, "odd": lambda data, ctx: object()})
    assert worker.run_once() and worker.run_once() and not worker.run_once()
    assert "ZeroDivisionError" in engine.run(one)["steps"][0]["error"]
    assert "not JSON serializable" in engine.run(two)["steps"][0]["error"]


def test_a_stuck_step_goes_to_another_worker(tmp_path):
    engine, started, release, calls = Engine(tmp_path / "e.db"), threading.Event(), threading.Event(), []
    engine.register({"name": "flow", "steps": [{"id": "a", "task": "t", "timeout_seconds": 0.3}]})
    run_id = engine.start("flow")

    def sometimes_stuck(data, ctx):
        calls.append(ctx.attempt)
        started.set()
        if ctx.attempt == 1:
            release.wait(20)
        return ctx.attempt

    stuck = threading.Thread(target=Worker(engine, {"t": sometimes_stuck}, lease_seconds=0.3).run_once)
    stuck.start()
    assert started.wait(15)  # the stuck worker must hold the step before the helper looks for work
    helper, end = Worker(engine, {"t": sometimes_stuck}, lease_seconds=5), time.monotonic() + 15
    while engine.run(run_id)["status"] == "running" and time.monotonic() < end:
        helper.run_once()
        time.sleep(0.02)
    release.set()
    stuck.join()
    assert calls == [1, 2] and engine.run(run_id)["steps"][0]["output"] == 2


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


def test_killing_a_worker_mid_payment_charges_the_customer_once():
    result = subprocess.run([sys.executable, "-m", "workflow_engine", "demo"], cwd=ROOT, capture_output=True, text=True, timeout=90, env={**os.environ, "DEMO_PACE": "0.3"})
    assert result.returncode == 0, result.stderr
    assert "worker_lost" in result.stderr and "charged 1 time" in result.stderr
