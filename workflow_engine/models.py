"""Small shared types."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Claim:
    """A step that has been handed to a worker."""
    run_id: str
    step_id: str
    task: str
    input: Any
    attempt: int
    token: int
    timeout_seconds: float

    @property
    def key(self) -> str:
        """The same on every attempt, so outside systems can spot a repeat."""
        return f"{self.run_id}:{self.step_id}"


@dataclass(frozen=True)
class Context:
    """What a task is told about the step it is doing."""
    run_id: str
    step_id: str
    attempt: int
    key: str
