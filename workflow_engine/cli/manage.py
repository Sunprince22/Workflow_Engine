"""Commands that do one thing and stop."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from ..access import ROLES
from ..definition import validate
from ..engine import Engine
from ..errors import DefinitionError

logger = logging.getLogger("workflow_engine")


def read_json(text: str, what: str):
    try:
        return json.loads(text)
    except json.JSONDecodeError as problem:
        raise DefinitionError(f"{what} is not valid JSON: {problem}") from None


def when(moment: float | None) -> str:
    return datetime.fromtimestamp(moment, timezone.utc).strftime("%Y-%m-%d %H:%M:%S") if moment else "-"


def check(args) -> None:
    for file in args.files:
        definition = validate(read_json(Path(file).read_text(encoding="utf-8"), file))
        logger.info("%s is valid: %s, %d steps", file, definition["name"], len(definition["steps"]))


def add(args) -> None:
    engine = Engine(args.db)
    for file in args.files:
        saved = engine.register(read_json(Path(file).read_text(encoding="utf-8"), file))
        logger.info("%s is saved as version %d", saved["name"], saved["version"])


def start(args) -> None:
    logger.info("%s", Engine(args.db).start(args.workflow, read_json(args.input, "the input"), args.key))


def runs(args) -> None:
    for run in Engine(args.db).runs(args.limit, args.status):
        logger.info("%s  %s  %-11s %s version %d", run["id"], when(run["created_at"]), run["status"], run["workflow"], run["version"])


def show(args) -> None:
    run = Engine(args.db).run(args.run_id)
    logger.info("%s version %d: %s", run["workflow"], run["version"], run["status"])
    for step in run["steps"]:
        logger.info("  %-20s %-10s %s", step["id"], step["status"], step["error"] or "")
    logger.info("What happened:")
    for event in run["events"]:
        logger.info("  %8.1f s  %-20s %-20s %s", event["at"] - run["created_at"], event["type"].replace("_", " "), event["step_id"] or "", event["detail"])


def cancel(args) -> None:
    Engine(args.db).cancel(args.run_id)
    logger.info("%s is stopping", args.run_id)


def retry(args) -> None:
    Engine(args.db).retry(args.run_id)
    logger.info("%s is carrying on", args.run_id)


def stats(args) -> None:
    for name, value in Engine(args.db).stats().items():
        logger.info("%s: %s", name.replace("_", " "), json.dumps(value))


def cleanup(args) -> None:
    logger.info("%d old runs deleted", Engine(args.db).cleanup(args.days, args.include_problems))


def schedule_add(args) -> None:
    saved = Engine(args.db).add_schedule(args.name, args.workflow, args.cron, read_json(args.input, "the input"))
    logger.info("%s will first run at %s UTC", saved["name"], when(saved["next_at"]))


def schedule_list(args) -> None:
    for s in Engine(args.db).schedules():
        logger.info("%-20s %-15s %-20s next %s UTC", s["name"], s["cron"], s["workflow"], when(s["next_at"]))


def schedule_remove(args) -> None:
    Engine(args.db).remove_schedule(args.name)
    logger.info("%s is removed", args.name)


def key_add(args) -> None:
    key = Engine(args.db).add_key(args.name, args.role)
    logger.info("%s\nKeep it somewhere safe. It cannot be shown again.", key)


def key_list(args) -> None:
    for key in Engine(args.db).keys():
        logger.info("%-20s %-10s made %s UTC", key["name"], key["role"], when(key["created_at"]))


def key_remove(args) -> None:
    Engine(args.db).remove_key(args.name)
    logger.info("%s is removed", args.name)


def add_commands(commands) -> None:
    def command(group, name: str, function, text: str, *arguments: str):
        p = group.add_parser(name, help=text)
        for argument in arguments:
            p.add_argument(argument)
        p.set_defaults(run=function)
        return p

    command(commands, "check", check, "check workflow files without saving them").add_argument("files", nargs="+")
    command(commands, "add", add, "save workflow files").add_argument("files", nargs="+")
    p = command(commands, "start", start, "start a run", "workflow")
    p.add_argument("--input", default="{}", help="JSON")
    p.add_argument("--key", help="sending the same key twice starts only one run")
    p = command(commands, "runs", runs, "list runs")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--status")
    command(commands, "show", show, "show one run and everything that happened", "run_id")
    command(commands, "cancel", cancel, "stop a run", "run_id")
    command(commands, "retry", retry, "carry on a failed run", "run_id")
    command(commands, "stats", stats, "show how busy things are")
    p = command(commands, "cleanup", cleanup, "delete old finished runs for good")
    p.add_argument("--days", type=float, required=True, help="delete runs that finished more than this many days ago")
    p.add_argument("--include-problems", action="store_true", help="also delete runs that failed")

    group = commands.add_parser("schedule", help="start workflows by the clock").add_subparsers(required=True, metavar="action")
    command(group, "add", schedule_add, "add a schedule (times are UTC)", "name", "workflow", "cron").add_argument("--input", default="{}", help="JSON")
    command(group, "list", schedule_list, "list schedules")
    command(group, "remove", schedule_remove, "remove a schedule", "name")

    group = commands.add_parser("key", help="decide who can use the API").add_subparsers(required=True, metavar="action")
    command(group, "add", key_add, "make a key", "name").add_argument("--role", choices=ROLES, required=True)
    command(group, "list", key_list, "list keys")
    command(group, "remove", key_remove, "remove a key", "name")
