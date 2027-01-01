"""Workflows that start by themselves."""
import threading

import pytest

from helpers import do, flow, step
from workflow_engine import Conflict, DefinitionError, NotFound


@pytest.fixture(autouse=True)
def workflow(engine):
    engine.register(flow(step("a")))


def test_a_schedule_starts_a_run_on_time_and_only_once(engine, clock):
    engine.add_schedule("often", "flow", "* * * * *", {"n": 1})
    assert engine.run_due_schedules() == []
    clock.now += 60
    [run_id] = engine.run_due_schedules()
    assert engine.run_due_schedules() == [] and engine.run(run_id)["input"] == {"n": 1}
    assert engine.schedules()[0]["last_run"] == run_id


def test_missed_times_are_not_all_made_up_for(engine, clock):
    engine.add_schedule("often", "flow", "* * * * *")
    clock.now += 86400
    assert len(engine.run_due_schedules()) == 1 and engine.schedules()[0]["next_at"] > clock.now


def test_many_workers_looking_at_once_start_one_run(engine, clock):
    engine.add_schedule("often", "flow", "* * * * *")
    clock.now += 60
    lookers = [threading.Thread(target=engine.run_due_schedules) for _ in range(8)]
    [t.start() for t in lookers], [t.join() for t in lookers]
    assert len(engine.runs()) == 1


def test_a_schedule_uses_the_newest_version(engine, clock):
    engine.add_schedule("often", "flow", "* * * * *")
    engine.register(flow(step("new")))
    clock.now += 60
    engine.run_due_schedules()
    assert do(engine).step_id == "new"


def test_mistakes_are_refused(engine):
    engine.add_schedule("one", "flow", "@daily")
    with pytest.raises(Conflict):
        engine.add_schedule("one", "flow", "@daily")
    with pytest.raises(NotFound):
        engine.add_schedule("two", "ghost", "@daily")
    with pytest.raises(DefinitionError):
        engine.add_schedule("bad name", "flow", "@daily")
    engine.remove_schedule("one")
    with pytest.raises(NotFound):
        engine.remove_schedule("one")
