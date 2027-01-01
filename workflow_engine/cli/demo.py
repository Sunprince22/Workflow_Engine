"""The demo: real worker programs, a real crash, and a made-up shop to check the result."""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

from ..engine import Engine

logger = logging.getLogger("workflow_engine")
PATIENCE = 40


def demo(args) -> int:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        os.environ["DEMO_SHOP"] = str(Path(folder) / "shop.db")
        from examples import orders
        engine = Engine(Path(folder) / "engine.db")
        engine.register(json.loads((Path(orders.__file__).parent / "order.json").read_text(encoding="utf-8")))
        good = refund(engine, orders) if args.refund else crash(engine, orders)
    logger.info("%s", "It worked." if good else "Something went wrong.")
    return 0 if good else 1


def crash(engine: Engine, orders) -> bool:
    """Kill a worker right after it takes a payment, then let another one finish the order."""
    first = second = None
    try:
        logger.info("1. An order comes in and one worker starts on it.")
        run_id = engine.start("order", {"item": "desk lamp", "price": 40})
        first = start_worker(engine)
        wait_for(lambda: counts(orders)["charge_calls"] == 1, "the payment")
        first.kill()
        first.wait()
        logger.info("2. The payment went through, and the worker was killed before it could say so.")
        second = start_worker(engine)
        logger.info("3. A new worker starts. It knows nothing except what is in the database.")
        wait_for(lambda: engine.run(run_id)["finished_at"], "the order to finish")
    finally:
        stop(first, second)
    status, shop = history(engine, run_id), counts(orders)
    logger.info("4. Order: %s. The charge step ran %d times. The customer was charged %d time(s).", status, shop["charge_calls"], shop["payments"])
    return status == "done" and shop["charge_calls"] == 2 and shop["payments"] == 1


def refund(engine: Engine, orders) -> bool:
    """Let the packing fail after the payment, and check that the money goes back."""
    worker = None
    try:
        logger.info("1. An order comes in for something that will break while it is packed.")
        run_id = engine.start("order", {"item": "cracked vase", "price": 150})
        worker = start_worker(engine)
        wait_for(lambda: engine.run(run_id)["finished_at"], "the order to finish")
    finally:
        stop(worker)
    status, shop = history(engine, run_id), counts(orders)
    logger.info("2. Order: %s. Payments: %d, refunded: %d. Items still held on the shelf: %d.", status, shop["payments"], shop["refunded"], shop["reservations"])
    return status == "undone" and shop["payments"] == shop["refunded"] == 1 and shop["reservations"] == 0


def start_worker(engine: Engine) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-m", "workflow_engine", "--db", engine.path, "worker", "--tasks", "examples.orders", "--lease", "2"], stdout=subprocess.DEVNULL)


def stop(*workers) -> None:
    for worker in filter(None, workers):
        if worker.poll() is None:
            worker.kill()
        worker.wait()


def wait_for(check, what: str) -> None:
    end = time.monotonic() + PATIENCE
    while not check():
        if time.monotonic() > end:
            raise TimeoutError(f"gave up waiting for {what}")
        time.sleep(0.05)


def counts(orders) -> dict[str, int]:
    with closing(orders.shop()) as db:
        found = {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("charge_calls", "payments", "reservations")}
        found["refunded"] = db.execute("SELECT COUNT(*) FROM payments WHERE refunded = 1").fetchone()[0]
    return found


def history(engine: Engine, run_id: str) -> str:
    run = engine.run(run_id)
    for event in run["events"]:
        logger.info("   %5.1f s  %-20s %-13s %s", event["at"] - run["created_at"], event["type"].replace("_", " "), event["step_id"] or "", event["detail"])
    return run["status"]


def add_commands(commands) -> None:
    p = commands.add_parser("demo", help="kill a worker halfway through an order and watch it recover")
    p.add_argument("--refund", action="store_true", help="instead, let the order fail after payment and watch the refund")
    p.set_defaults(run=demo)
