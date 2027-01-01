"""References such as ${steps.check.output.total}, and the conditions that decide whether a step runs."""
from __future__ import annotations

import re
from typing import Any

from .errors import DefinitionError

REF = re.compile(r"^\$\{(input|steps\.([A-Za-z0-9_-]+)\.output)((?:\.[A-Za-z0-9_-]+)*)\}$")
SKIPPED = object()  # stands in for the output of a step that was skipped

COMPARE = {
    "equal": lambda a, b: a == b,
    "not_equal": lambda a, b: a != b,
    "more_than": lambda a, b: a > b,
    "at_least": lambda a, b: a >= b,
    "less_than": lambda a, b: a < b,
    "at_most": lambda a, b: a <= b,
    "one_of": lambda a, b: a in b,
}


def references(value: Any) -> list[str]:
    """Every step whose output this value uses."""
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
    """Replace references with real values. A skipped step gives null. Raises KeyError when a value is missing."""
    if isinstance(value, dict):
        return {k: resolve(v, run_input, outputs) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(v, run_input, outputs) for v in value]
    if isinstance(value, str) and (match := REF.match(value)):
        current = outputs[match.group(2)] if match.group(2) else run_input
        if current is SKIPPED:
            return None
        for part in filter(None, match.group(3).split(".")):
            if not isinstance(current, dict) or part not in current:
                raise KeyError(f"{value} has no value")
            current = current[part]
        return current
    return value


def compare(left: Any, how: str, right: Any) -> bool:
    try:
        return bool(COMPARE[how](left, right))
    except TypeError:
        raise ValueError(f"cannot check whether {left!r} is {how.replace('_', ' ')} {right!r}") from None


def check_condition(raw: Any, where: str) -> dict:
    if not isinstance(raw, dict) or set(raw) != {"left", "is", "right"}:
        raise DefinitionError(f"{where}: 'when' needs exactly left, is and right")
    if not isinstance(raw["is"], str) or raw["is"] not in COMPARE:
        raise DefinitionError(f"{where}: 'is' must be one of {', '.join(COMPARE)}")
    return raw


def condition_met(condition: dict, run_input: Any, outputs: dict[str, Any]) -> bool:
    return compare(resolve(condition["left"], run_input, outputs), condition["is"], resolve(condition["right"], run_input, outputs))
