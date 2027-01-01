"""The command line."""
from __future__ import annotations

import argparse
import logging
import sys

from ..errors import Conflict, DefinitionError, NotFound
from . import demo, manage, services

logger = logging.getLogger("workflow_engine")


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="workflow_engine", description="A small workflow engine that keeps its place when things crash.")
    parser.add_argument("--db", default="data/engine.db", help="where everything is saved")
    commands = parser.add_subparsers(required=True, metavar="command")
    for part in (services, manage, demo):
        part.add_commands(commands)
    args = parser.parse_args(arguments)
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout, force=True)
    try:
        return args.run(args) or 0
    except (Conflict, DefinitionError, NotFound, ValueError, OSError) as problem:
        logger.error("Problem: %s", problem.args[0] if len(problem.args) == 1 else problem)
        return 1
