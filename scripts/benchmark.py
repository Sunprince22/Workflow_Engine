"""How many steps can the engine finish each second? Run with: python scripts/benchmark.py

The steps do nothing, so this measures only the engine: handing out steps, saving results and opening the next ones."""
from __future__ import annotations

import argparse
import logging
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from workflow_engine import Engine  # noqa: E402

logger = logging.getLogger("benchmark")
WORKFLOW = {"name": "bench", "steps": [{"id": f"s{i}", "task": "nothing", "needs": [f"s{i - 1}"] if i else []} for i in range(5)]}
WORKER = """import sys
from workflow_engine import Engine, Worker
worker = Worker(Engine(sys.argv[1]), {"nothing": lambda data, ctx: None})
print("ready", flush=True)
sys.stdin.readline()
while worker.run_once():
    pass
"""


def measure(workers: int, runs: int) -> float:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        engine = Engine(Path(folder) / "bench.db")
        engine.register(WORKFLOW)
        for _ in range(runs):
            engine.start("bench")
        programs = [subprocess.Popen([sys.executable, "-c", WORKER, engine.path], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) for _ in range(workers)]
        for program in programs:
            program.stdout.readline()  # start the clock only when every worker is ready
        begin = time.perf_counter()
        for program in programs:
            program.stdin.write("go\n")
            program.stdin.flush()
        for program in programs:
            program.wait(timeout=120)
        seconds = time.perf_counter() - begin
        if engine.stats()["runs"] != {"done": runs}:
            raise RuntimeError(f"not every run finished: {engine.stats()}")
        return runs * 5 / seconds


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=100)
    for count in (1, 2, 4):
        logger.info("%d worker(s): %.0f steps a second", count, measure(count, parser.parse_args().runs))
