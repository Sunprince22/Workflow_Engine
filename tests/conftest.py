"""Shared pieces for the tests."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).parent))

from workflow_engine import Engine  # noqa: E402


class Clock:
    """A clock the tests can move by hand, so nothing has to wait."""

    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def engine(tmp_path, clock):
    return Engine(tmp_path / "engine.db", clock)
