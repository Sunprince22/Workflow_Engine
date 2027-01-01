"""What a workflow looks like, and the checks it must pass before it can run."""
from __future__ import annotations

import re
from typing import Any

REF = re.compile(r"^\$\{(input|steps\.([A-Za-z0-9_-]+)\.output)((?:\.[A-Za-z0-9_-]+)*)\}$")
NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
STEP_KEYS = {"id", "task", "needs", "input", "max_attempts", "backoff_seconds", "timeout_seconds", "delay_seconds"}
DEFAULTS = {"max_attempts": 3, "backoff_seconds": 1.0, "timeout_seconds": 300.0, "delay_seconds": 0.0}


class DefinitionError(ValueError):
    """The workflow is not valid. The message says what to fix."""


def _number(step: dict, key: str, low: float, whole: bool = False) -> float | int:
    value = step.get(key, DEFAULTS[key])
    if isinstance(value, bool) or not isinstance(value, int if whole else (int, float)) or not low <= value <= 31_536_000:
        raise DefinitionError(f"step '{step['id']}': {key} must be {'a whole number' if whole else 'a number'} of at least {low}")
    return value


def references(value: Any) -> list[str]:
    """Every step whose output this input uses."""
    if isinstance(value, dict):
        return [s for v in value.values() for s in references(v)]
    if isinstance(value, list):
        return [s for v in value for s in references(v)]
    if isinstance(value, str) and value.startswith("${"):
        match = REF.match(value)
        if not match:
            raise DefinitionError(f"'{value}' is not a valid reference. Use ${{input.name}} or ${{steps.id.output.name}}")
        return [match.group(2)] if match.group(2) else []
    return []


def resolve(value: Any, run_input: Any, outputs: dict[str, Any]) -> Any:
    """Replace references with real values. Raises KeyError when a value is missing."""
    if isinstance(value, dict):
        return {k: resolve(v, run_input, outputs) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(v, run_input, outputs) for v in value]
    if isinstance(value, str) and (match := REF.match(value)):
        current = outputs[match.group(2)] if match.group(2) else run_input
        for part in filter(None, match.group(3).split(".")):
            if not isinstance(current, dict) or part not in current:
                raise KeyError(f"{value} has no value")
            current = current[part]
        return current
    return value


def validate(raw: Any) -> dict:
    """Check a workflow and fill in the defaults."""
    if not isinstance(raw, dict) or not isinstance(raw.get("name"), str) or not NAME.match(raw["name"]):
        raise DefinitionError("a workflow needs a name made of letters, numbers, - or _")
    if not isinstance(raw.get("steps"), list) or not 1 <= len(raw["steps"]) <= 500:
        raise DefinitionError("a workflow needs between 1 and 500 steps")

    steps: dict[str, dict] = {}
    for step in raw["steps"]:
        if not isinstance(step, dict) or not isinstance(step.get("id"), str) or not NAME.match(step["id"]):
            raise DefinitionError("every step needs an id made of letters, numbers, - or _")
        if step["id"] in steps:
            raise DefinitionError(f"step '{step['id']}' appears twice")
        if unknown := set(step) - STEP_KEYS:
            raise DefinitionError(f"step '{step['id']}' has unknown settings: {', '.join(sorted(unknown))}")
        if not isinstance(step.get("task"), str) or not step["task"]:
            raise DefinitionError(f"step '{step['id']}' needs a task")
        needs = step.get("needs", [])
        if not isinstance(needs, list) or not all(isinstance(n, str) for n in needs):
            raise DefinitionError(f"step '{step['id']}': needs must be a list of step ids")
        steps[step["id"]] = {
            "id": step["id"], "task": step["task"], "needs": list(dict.fromkeys(needs)), "input": step.get("input", {}),
            "max_attempts": _number(step, "max_attempts", 1, whole=True),
            "backoff_seconds": _number(step, "backoff_seconds", 0),
            "timeout_seconds": _number(step, "timeout_seconds", 0.1),
            "delay_seconds": _number(step, "delay_seconds", 0),
        }

    for step in steps.values():
        for need in step["needs"]:
            if need not in steps:
                raise DefinitionError(f"step '{step['id']}' needs '{need}', which does not exist")

    # Work out the order. Anything left over is part of a loop.
    before: dict[str, set[str]] = {}
    left = dict(steps)
    while left:
        ready = [s for s in left.values() if all(n in before for n in s["needs"])]
        if not ready:
            raise DefinitionError(f"these steps wait for each other in a loop: {', '.join(sorted(left))}")
        for step in ready:
            before[step["id"]] = set(step["needs"]).union(*(before[n] for n in step["needs"]))
            del left[step["id"]]

    for step in steps.values():
        for used in references(step["input"]):
            if used not in before[step["id"]]:
                raise DefinitionError(f"step '{step['id']}' uses the output of '{used}' but does not wait for it")
    return {"name": raw["name"], "steps": list(steps.values())}
