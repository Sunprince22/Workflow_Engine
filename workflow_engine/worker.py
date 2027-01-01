"""A worker: takes a step, does it, saves the result, and asks for the next one."""
from __future__ import annotations

import logging
import os
import socket
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any, Callable

from .engine import Claim, Engine

logger = logging.getLogger(__name__)
TASKS: dict[str, Callable[[Any, "Context"], Any]] = {}


@dataclass(frozen=True)
class Context:
    run_id: str
    step_id: str
    attempt: int
    key: str  # the same on every attempt: pass it to outside systems so they can spot a repeat


def task(name: str):
    """Make a function available to workflows under this name."""
    def add(function):
        if name in TASKS and TASKS[name] is not function:
            raise ValueError(f"there are two tasks called '{name}'")
        TASKS[name] = function
        return function
    return add


class Worker:
    def __init__(self, engine: Engine, tasks: dict | None = None, name: str | None = None, lease_seconds: float = 10):
        self.engine, self.tasks, self.lease_seconds = engine, TASKS if tasks is None else tasks, lease_seconds
        self.name = name or f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:4]}"

    def _keep_lease(self, claim: Claim, finished: threading.Event) -> None:
        # Renewing stops at the time limit. The lease then runs out and the step goes to another worker.
        deadline = time.monotonic() + claim.timeout_seconds
        while not finished.wait(self.lease_seconds / 3):
            if time.monotonic() > deadline:
                logger.warning("%s went over its time limit", claim.key)
                return
            try:
                if not self.engine.heartbeat(claim, self.lease_seconds):
                    return
            except Exception:
                logger.exception("could not renew %s", claim.key)

    def run_once(self) -> bool:
        """Do one step. False when there was nothing to do."""
        claim = self.engine.claim(self.name, self.tasks, self.lease_seconds)
        if not claim:
            return False
        finished = threading.Event()
        threading.Thread(target=self._keep_lease, args=(claim, finished), daemon=True).start()
        try:
            try:
                output = self.tasks[claim.task](claim.input, Context(claim.run_id, claim.step_id, claim.attempt, claim.key))
                saved = self.engine.complete(claim, output)
            except Exception as problem:
                logger.info("%s failed: %s", claim.key, problem)
                saved = self.engine.fail(claim, f"{type(problem).__name__}: {problem}")
        finally:
            finished.set()
        if not saved:
            logger.warning("%s was taken by another worker, so this result was ignored", claim.key)
        return True

    def run_forever(self, stop: threading.Event | None = None, poll_seconds: float = 0.2) -> None:
        stop = stop or threading.Event()
        logger.info("worker %s is ready", self.name)
        while not stop.is_set():
            try:
                busy = self.run_once()
            except Exception:
                logger.exception("the worker hit a problem and will carry on")
                busy = False
            if not busy:
                stop.wait(poll_seconds)
