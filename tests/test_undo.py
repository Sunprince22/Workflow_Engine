"""Taking back finished work when a run fails."""
import pytest

from helpers import begin, do, event_types, flow, states, step
from workflow_engine import Conflict, DefinitionError, validate


def undoable(id, *needs, **more):
    return step(id, *needs, undo="undo", max_attempts=1, **more)


def fail(engine):
    claim = engine.claim("w", ["t", "undo"])
    engine.fail(claim, "broken")
    return claim


def start(engine, *steps):
    return begin(engine, *steps, on_failure="undo")


def test_finished_steps_are_undone_last_one_first(engine):
    run_id = start(engine, undoable("a"), step("no_undo", "a"), undoable("b", "no_undo"), step("bad", "b", max_attempts=1), step("never", "bad"))
    for output in ("A", "N", "B"):
        do(engine, output)
    fail(engine)
    assert engine.run(run_id)["status"] == "undoing"
    b = do(engine)
    assert (b.step_id, b.input) == ("b:undo", {"input": {}, "output": "B", "key": f"{run_id}:b"})
    assert do(engine).step_id == "a:undo"
    assert engine.run(run_id)["status"] == "undone" and states(engine, run_id)["never"] == "cancelled"
    with pytest.raises(Conflict):
        engine.retry(run_id)


def test_a_failed_step_is_undone_too_because_it_may_have_done_its_work(engine):
    start(engine, undoable("a"))
    fail(engine)
    assert do(engine).input["output"] is None


def test_steps_that_never_started_are_not_undone(engine):
    run_id = start(engine, step("bad", max_attempts=1), undoable("later", "bad"))
    fail(engine)
    assert engine.run(run_id)["status"] == "undone" and "later:undo" not in states(engine, run_id)


def test_undoing_waits_for_steps_still_being_worked_on(engine):
    run_id = start(engine, step("bad", max_attempts=1), undoable("busy"))
    bad, busy = engine.claim("w1", ["t"]), engine.claim("w2", ["t"])
    engine.fail(bad, "broken")
    assert engine.claim("w3", ["t", "undo"]) is None
    assert engine.complete(busy, "paid")
    assert do(engine).input["output"] == "paid" and engine.run(run_id)["status"] == "undone"


def test_undoing_carries_on_when_the_busy_worker_dies_or_fails(engine, clock):
    run_id = start(engine, step("bad", max_attempts=1), undoable("busy"))
    bad = engine.claim("w1", ["t"])
    engine.claim("w2", ["t"], lease_seconds=5)
    engine.fail(bad, "broken")
    clock.now += 5
    assert do(engine).step_id == "busy:undo"
    assert engine.run(run_id)["status"] == "undone"

    second = engine.start("flow")
    bad, busy = engine.claim("w1", ["t"]), engine.claim("w2", ["t"])
    engine.fail(bad, "broken")
    engine.fail(busy, "also broken")
    assert do(engine).step_id == "busy:undo" and engine.run(second)["status"] == "undone"


def test_an_undo_is_retried_and_can_be_carried_on_by_a_person(engine, clock):
    run_id = start(engine, undoable("a"), step("b", "a", undo="undo", max_attempts=2, backoff_seconds=1), step("bad", "b", max_attempts=1))
    do(engine), do(engine), fail(engine)
    for _ in range(2):
        assert fail(engine).step_id == "b:undo"
        clock.now += 1
    assert engine.run(run_id)["status"] == "undo_failed" and engine.claim("w", ["undo"]) is None
    engine.retry(run_id)
    assert [do(engine).step_id, do(engine).step_id] == ["b:undo", "a:undo"]
    assert engine.run(run_id)["status"] == "undone" and "run_undo_failed" in event_types(engine, run_id)


def test_cancelling_takes_back_the_work(engine):
    run_id = start(engine, undoable("a"), step("b", "a"))
    do(engine)
    engine.cancel(run_id)
    assert do(engine).step_id == "a:undo" and engine.run(run_id)["status"] == "undone"
    with pytest.raises(Conflict):
        engine.cancel(run_id)


def test_nothing_is_undone_unless_the_workflow_asks_for_it(engine):
    run_id = begin(engine, undoable("a"), step("bad", "a", max_attempts=1))
    do(engine), fail(engine)
    assert engine.run(run_id)["status"] == "failed" and engine.claim("w", ["undo"]) is None


@pytest.mark.parametrize("bad", [flow(step("a", undo=5)), flow(step("a"), on_failure="maybe"), flow(step("a"), colour="red")])
def test_broken_settings_are_refused(bad):
    with pytest.raises(DefinitionError):
        validate(bad)
