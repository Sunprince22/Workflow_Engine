"""Steps that only run when a check passes."""
import pytest

from helpers import begin, do, do_all, flow, states, step
from workflow_engine import DefinitionError, validate
from workflow_engine.expressions import compare

BIG = {"left": "${input.price}", "is": "at_least", "right": 100}


@pytest.mark.parametrize("price, expected", [(100, "done"), (99, "skipped")])
def test_a_step_runs_only_when_its_condition_is_met(engine, price, expected):
    run_id = begin(engine, step("a"), step("insure", "a", when=BIG), step("ship", "a", "insure"), run_input={"price": price})
    do_all(engine)
    assert states(engine, run_id) == {"a": "done", "insure": expected, "ship": "done"} and engine.run(run_id)["status"] == "done"


def test_steps_that_only_follow_skipped_steps_are_skipped_too(engine):
    run_id = begin(engine, step("gate", when=BIG), step("after", "gate"), step("last", "after"), run_input={"price": 1})
    assert states(engine, run_id) == dict.fromkeys(["gate", "after", "last"], "skipped") and engine.run(run_id)["status"] == "done"


def test_a_condition_can_use_an_earlier_result(engine):
    run_id = begin(engine, step("a"), step("yes", "a", when={"left": "${steps.a.output.kind}", "is": "one_of", "right": ["x", "y"]}),
                   step("no", "a", when={"left": "${steps.a.output.kind}", "is": "not_equal", "right": "x"}))
    do(engine, {"kind": "x"})
    assert states(engine, run_id) == {"a": "done", "yes": "ready", "no": "skipped"}


def test_the_result_of_a_skipped_step_is_empty(engine):
    begin(engine, step("a"), step("maybe", "a", when=BIG), step("z", "a", "maybe", input={"got": "${steps.maybe.output.deep.value}"}), run_input={"price": 1})
    do(engine)
    assert do(engine).input == {"got": None}


@pytest.mark.parametrize("run_input, reason", [({}, "has no value"), ({"price": "ten"}, "cannot check whether 'ten' is at least 100")])
def test_a_condition_that_cannot_be_checked_fails_the_run(engine, run_input, reason):
    run = engine.run(begin(engine, step("a", when=BIG), run_input=run_input))
    assert run["status"] == "failed" and reason in run["steps"][0]["error"]


@pytest.mark.parametrize("when", [None, {"left": 1}, {"left": 1, "is": "like", "right": 1}, {"left": 1, "is": ["equal"], "right": 1}, {"left": "${steps.b.output}", "is": "equal", "right": 1}])
def test_broken_conditions_are_refused(when):
    with pytest.raises(DefinitionError):
        validate(flow(step("a", when=when), step("b")))


@pytest.mark.parametrize("left, how, right, answer", [(1, "equal", 1.0, True), (2, "more_than", 2, False), (2, "at_most", 2, True), (1, "less_than", 2, True), ("a", "one_of", ["b"], False)])
def test_comparisons(left, how, right, answer):
    assert compare(left, how, right) is answer
