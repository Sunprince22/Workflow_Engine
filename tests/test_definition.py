"""Broken workflows are refused, with a reason."""
import pytest

from helpers import flow, step
from workflow_engine import DefinitionError, validate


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
