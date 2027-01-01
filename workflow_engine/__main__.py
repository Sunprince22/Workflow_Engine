"""Command line: python -m workflow_engine serve | worker | demo"""
from __future__ import annotations

import argparse
import importlib
import logging
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path

from .engine import Engine
from .worker import TASKS, Worker

logger = logging.getLogger("workflow_engine")


def serve(args) -> int:
    import uvicorn

    from .api import create_app
    engine = Engine(args.db)
    if args.example:
        from examples.orders import WORKFLOW
        engine.register(WORKFLOW)
    uvicorn.run(create_app(engine), host="127.0.0.1", port=args.port, log_level="warning")
    return 0


def work(args) -> int:
    for module in args.tasks:
        importlib.import_module(module)
    stop = threading.Event()
    for name in ("SIGINT", "SIGTERM"):
        signal.signal(getattr(signal, name), lambda *_: stop.set())
    Worker(Engine(args.db), TASKS, lease_seconds=args.lease).run_forever(stop)
    return 0


def demo(args) -> int:
    """Kill a worker right after it takes a payment, then let another one finish the order."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        os.environ["DEMO_SHOP"] = str(Path(folder) / "shop.db")
        from examples.orders import SAMPLE_INPUT, WORKFLOW, shop
        engine = Engine(Path(folder) / "engine.db")
        command = [sys.executable, "-m", "workflow_engine", "--db", engine.path, "worker", "--tasks", "examples.orders", "--lease", "2"]
        engine.register(WORKFLOW)
        run_id = engine.start("order", SAMPLE_INPUT)
        workers = []

        def payments() -> tuple[int, int]:
            with closing(shop()) as db:
                return tuple(db.execute("SELECT (SELECT COUNT(*) FROM charge_calls), (SELECT COUNT(*) FROM payments)").fetchone())

        def wait_for(check, what: str) -> None:
            end = time.monotonic() + 40
            while not check():
                if time.monotonic() > end:
                    raise TimeoutError(f"gave up waiting for {what}")
                time.sleep(0.05)

        try:
            logger.info("1. An order comes in and one worker starts on it.")
            workers.append(subprocess.Popen(command, stderr=subprocess.DEVNULL))
            wait_for(lambda: payments()[0] == 1, "the payment")
            workers[0].kill()
            workers[0].wait()
            logger.info("2. The payment went through, and the worker was killed before it could say so.")
            workers.append(subprocess.Popen(command, stderr=subprocess.DEVNULL))
            logger.info("3. A new worker starts. It knows nothing except what is in the database.")
            wait_for(lambda: engine.run(run_id)["status"] != "running", "the order to finish")
        finally:
            for worker in workers:
                if worker.poll() is None:
                    worker.kill()
                worker.wait()
        result, (calls, paid) = engine.run(run_id), payments()
        for event in result["events"]:
            logger.info("   %5.1f s  %-20s %-8s %s", event["at"] - result["created_at"], event["type"], event["step_id"] or "", event["detail"])
        good = result["status"] == "done" and calls == 2 and paid == 1
        logger.info("4. Order: %s. Charge step ran %d times. Customer was charged %d time(s).", result["status"], calls, paid)
        logger.info("%s", "It worked." if good else "Something went wrong.")
        return 0 if good else 1


def main() -> int:
    parser = argparse.ArgumentParser(prog="workflow_engine", description="A small workflow engine that keeps its place when things crash.")
    parser.add_argument("--db", default="data/engine.db", help="where everything is saved")
    commands = parser.add_subparsers(required=True)
    p = commands.add_parser("serve", help="run the API and the web page")
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--example", action="store_true", help="add the example order workflow")
    p.set_defaults(run=serve)
    p = commands.add_parser("worker", help="run a worker (start as many as you like)")
    p.add_argument("--tasks", nargs="+", required=True, help="Python modules that define tasks, for example examples.orders")
    p.add_argument("--lease", type=float, default=10, help="seconds before a silent worker is replaced")
    p.set_defaults(run=work)
    commands.add_parser("demo", help="kill a worker halfway through an order and watch it recover").set_defaults(run=demo)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
