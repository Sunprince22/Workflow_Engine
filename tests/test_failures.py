"""Retries, lost workers and delays."""
from helpers import begin, event_types, states, step
from workflow_engine import Engine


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
