"""Starting, cancelling and carrying on runs, and workflow versions."""
import pytest

from helpers import begin, flow, states, step
from workflow_engine import Conflict, NotFound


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
