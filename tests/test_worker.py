"""The worker itself."""
import threading
import time

from workflow_engine import Engine, Worker


def test_a_worker_reports_errors_and_results_it_cannot_save(tmp_path):
    engine = Engine(tmp_path / "e.db")
    engine.register({"name": "flow", "steps": [{"id": "boom", "task": "boom", "max_attempts": 1}]})
    engine.register({"name": "odd", "steps": [{"id": "odd", "task": "odd", "max_attempts": 1}]})
    one, two = engine.start("flow"), engine.start("odd")
    worker = Worker(engine, {"boom": lambda data, ctx: 1 / 0, "odd": lambda data, ctx: object()})
    assert worker.run_once() and worker.run_once() and not worker.run_once()
    assert "ZeroDivisionError" in engine.run(one)["steps"][0]["error"]
    assert "not JSON serializable" in engine.run(two)["steps"][0]["error"]


def test_a_stuck_step_goes_to_another_worker(tmp_path):
    engine, started, release, calls = Engine(tmp_path / "e.db"), threading.Event(), threading.Event(), []
    engine.register({"name": "flow", "steps": [{"id": "a", "task": "t", "timeout_seconds": 0.3}]})
    run_id = engine.start("flow")

    def sometimes_stuck(data, ctx):
        calls.append(ctx.attempt)
        started.set()
        if ctx.attempt == 1:
            release.wait(20)
        return ctx.attempt

    stuck = threading.Thread(target=Worker(engine, {"t": sometimes_stuck}, lease_seconds=0.3).run_once)
    stuck.start()
    assert started.wait(15)  # the stuck worker must hold the step before the helper looks for work
    helper, end = Worker(engine, {"t": sometimes_stuck}, lease_seconds=5), time.monotonic() + 15
    while engine.run(run_id)["status"] == "running" and time.monotonic() < end:
        helper.run_once()
        time.sleep(0.02)
    release.set()
    stuck.join()
    assert calls == [1, 2] and engine.run(run_id)["steps"][0]["output"] == 2
