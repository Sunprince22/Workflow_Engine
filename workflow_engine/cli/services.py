"""Commands that keep running: the web server and the worker."""
from __future__ import annotations

import importlib
import os
import signal
import threading

from ..engine import Engine
from ..worker import TASKS, Worker

THIS_COMPUTER = ("127.0.0.1", "localhost", "::1")


def serve(args) -> None:
    import uvicorn

    from ..api import create_app
    engine = Engine(args.db)
    if args.host not in THIS_COMPUTER and not engine.keys():
        raise ValueError("other computers could reach this, so make a key first: python -m workflow_engine key add NAME --role operator")
    uvicorn.run(create_app(engine), host=args.host, port=args.port, log_level="warning")


def work(args) -> None:
    if args.files:
        os.environ["WORKFLOW_FILES"] = args.files
    for module in args.tasks:
        importlib.import_module(module)
    stop = threading.Event()
    for name in ("SIGINT", "SIGTERM"):
        signal.signal(getattr(signal, name), lambda *_: stop.set())
    Worker(Engine(args.db), TASKS, lease_seconds=args.lease).run_forever(stop)


def add_commands(commands) -> None:
    p = commands.add_parser("serve", help="run the API and the web page")
    p.add_argument("--host", default="127.0.0.1", help="the address to listen on (default: this computer only)")
    p.add_argument("--port", type=int, default=8080)
    p.set_defaults(run=serve)
    p = commands.add_parser("worker", help="run a worker (start as many as you like)")
    p.add_argument("--tasks", nargs="+", required=True, metavar="MODULE", help="Python modules that hold tasks, for example examples.orders")
    p.add_argument("--files", metavar="FOLDER", help="the only folder that file tasks may use")
    p.add_argument("--lease", type=float, default=10, help="seconds before a silent worker is replaced")
    p.set_defaults(run=work)
