"""What a workflow looks like, and the checks it must pass before it can run."""
from __future__ import annotations

import re
from typing import Any

from .errors import DefinitionError
from .expressions import check_condition, references

NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
WORKFLOW_KEYS = {"name", "steps", "on_failure"}
STEP_KEYS = {"id", "task", "needs", "input", "when", "undo", "max_attempts", "backoff_seconds", "timeout_seconds", "delay_seconds"}
DEFAULTS = {"max_attempts": 3, "backoff_seconds": 1.0, "timeout_seconds": 300.0, "delay_seconds": 0.0}
LONGEST = 31_536_000  # one year


def check_name(value: Any, what: str) -> str:
    if not isinstance(value, str) or not NAME.match(value):
        raise DefinitionError(f"{what} needs a name made of letters, numbers, - or _")
    return value


def _number(step: dict, key: str, low: float, whole: bool = False) -> float | int:
    value = step.get(key, DEFAULTS[key])
    if isinstance(value, bool) or not isinstance(value, int if whole else (int, float)) or not low <= value <= LONGEST:
        raise DefinitionError(f"step '{step['id']}': {key} must be {'a whole number' if whole else 'a number'} of at least {low}")
    return value


def _check_step(raw: Any) -> dict:
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not NAME.match(raw["id"]):
        raise DefinitionError("every step needs an id made of letters, numbers, - or _")
    where = f"step '{raw['id']}'"
    if unknown := set(raw) - STEP_KEYS:
        raise DefinitionError(f"{where} has unknown settings: {', '.join(sorted(map(str, unknown)))}")
    if not isinstance(raw.get("task"), str) or not raw["task"]:
        raise DefinitionError(f"{where} needs a task")
    needs = raw.get("needs", [])
    if not isinstance(needs, list) or not all(isinstance(n, str) for n in needs):
        raise DefinitionError(f"{where}: needs must be a list of step ids")
    step = {
        "id": raw["id"], "task": raw["task"], "needs": list(dict.fromkeys(needs)), "input": raw.get("input", {}),
        "max_attempts": _number(raw, "max_attempts", 1, whole=True),
        "backoff_seconds": _number(raw, "backoff_seconds", 0),
        "timeout_seconds": _number(raw, "timeout_seconds", 0.1),
        "delay_seconds": _number(raw, "delay_seconds", 0),
    }
    if "when" in raw:
        step["when"] = check_condition(raw["when"], where)
    if "undo" in raw:
        if not isinstance(raw["undo"], str) or not raw["undo"]:
            raise DefinitionError(f"{where}: undo must be the name of a task")
        step["undo"] = raw["undo"]
    return step


def in_order(steps: list[dict]) -> list[dict]:
    """Steps sorted so that each one comes after everything it needs."""
    placed: dict[str, dict] = {}
    left = {s["id"]: s for s in steps}
    while left:
        ready = [s for s in left.values() if all(n in placed for n in s["needs"])]
        if not ready:
            raise DefinitionError(f"these steps wait for each other in a loop: {', '.join(sorted(left))}")
        for step in ready:
            placed[step["id"]] = left.pop(step["id"])
    return list(placed.values())


def validate(raw: Any) -> dict:
    """Check a workflow and fill in the defaults."""
    if not isinstance(raw, dict):
        raise DefinitionError("a workflow must be a JSON object")
    check_name(raw.get("name"), "a workflow")
    if unknown := set(raw) - WORKFLOW_KEYS:
        raise DefinitionError(f"the workflow has unknown settings: {', '.join(sorted(map(str, unknown)))}")
    if not isinstance(raw.get("steps"), list) or not 1 <= len(raw["steps"]) <= 500:
        raise DefinitionError("a workflow needs between 1 and 500 steps")
    if raw.get("on_failure", "stop") not in ("stop", "undo"):
        raise DefinitionError("on_failure must be stop or undo")

    steps: dict[str, dict] = {}
    for item in raw["steps"]:
        step = _check_step(item)
        if step["id"] in steps:
            raise DefinitionError(f"step '{step['id']}' appears twice")
        steps[step["id"]] = step
    for step in steps.values():
        for need in step["needs"]:
            if need not in steps:
                raise DefinitionError(f"step '{step['id']}' needs '{need}', which does not exist")

    before: dict[str, set[str]] = {}
    for step in in_order(list(steps.values())):
        before[step["id"]] = set(step["needs"]).union(*(before[n] for n in step["needs"]))
        for used in references([step["input"], step.get("when")]):
            if used not in before[step["id"]]:
                raise DefinitionError(f"step '{step['id']}' uses the output of '{used}' but does not wait for it")

    definition = {"name": raw["name"], "steps": list(steps.values())}
    if raw.get("on_failure") == "undo":
        definition["on_failure"] = "undo"
    return definition
