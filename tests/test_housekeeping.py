"""Numbers, and clearing out old runs."""
import pytest

from helpers import begin, do, step


def test_the_numbers(engine, clock):
    begin(engine, step("a"), step("b"), step("later", delay_seconds=100))
    engine.claim("w1", ["t"])
    clock.now += 7
    assert engine.stats() == {"runs": {"running": 1}, "steps_waiting_for_a_worker": 1, "longest_wait_seconds": 7.0, "steps_running": 1, "busy_workers": 1}


def test_only_old_finished_runs_are_deleted(engine, clock):
    old = begin(engine, step("a", max_attempts=1))
    do(engine)
    failed = engine.start("flow")
    engine.fail(engine.claim("w", ["t"]), "broken")
    clock.now += 86400 * 8
    new, going = engine.start("flow"), engine.start("flow")
    do(engine)
    assert engine.cleanup(7) == 1
    assert {r["id"] for r in engine.runs()} == {failed, new, going}
    assert engine.cleanup(7, include_problems=True) == 1 and old not in {r["id"] for r in engine.runs()}
    with pytest.raises(ValueError):
        engine.cleanup(-1)
