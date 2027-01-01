import pytest
from fastapi.testclient import TestClient

from workflow_engine import Engine, Worker
from workflow_engine.api import create_app

FLOW = {"name": "flow", "steps": [{"id": "a", "task": "t", "max_attempts": 1}]}


@pytest.fixture
def engine(tmp_path):
    return Engine(tmp_path / "engine.db")


@pytest.fixture
def api(engine):
    return TestClient(create_app(engine))


def test_start_watch_and_finish_a_run(api, engine):
    assert api.post("/api/workflows", json=FLOW).json() == {"name": "flow", "version": 1}
    run_id = api.post("/api/runs", json={"workflow": "flow", "input": {"n": 1}}).json()["id"]
    Worker(engine, {"t": lambda data, ctx: "ok"}).run_once()
    run = api.get(f"/api/runs/{run_id}").json()
    assert run["status"] == "done" and run["steps"][0]["output"] == "ok" and api.get("/api/runs").json()[0]["id"] == run_id
    assert api.get("/api/workflows").json()[0]["steps"][0]["id"] == "a"


def test_failed_runs_can_be_retried_and_running_ones_cancelled(api, engine):
    api.post("/api/workflows", json=FLOW)
    run_id = api.post("/api/runs", json={"workflow": "flow"}).json()["id"]
    assert api.post(f"/api/runs/{run_id}/retry").status_code == 409
    Worker(engine, {"t": lambda data, ctx: 1 / 0}).run_once()
    assert api.post(f"/api/runs/{run_id}/retry").json()["status"] == "running"
    assert api.post(f"/api/runs/{run_id}/cancel").json()["status"] == "cancelled"


def test_mistakes_get_clear_answers(api):
    assert "between 1 and 500" in api.post("/api/workflows", json={"name": "x", "steps": []}).json()["error"]
    assert api.post("/api/runs", json={"workflow": "ghost"}).status_code == 404
    assert api.post("/api/runs", json={"workflow": "x", "extra": 1}).status_code == 422
    assert api.get("/api/runs/ghost").status_code == 404
    assert api.get("/api/runs?limit=0").status_code == 422




def test_a_worker_on_another_computer_can_do_a_step(api):
    api.post("/api/workflows", json=FLOW)
    run_id = api.post("/api/runs", json={"workflow": "flow"}).json()["id"]
    ask = {"worker": "far-away", "tasks": ["t"]}
    step = api.post("/api/work/claim", json=ask).json()
    assert step["key"] == f"{run_id}:a" and api.post("/api/work/claim", json=ask).status_code == 204
    mine = {k: step[k] for k in ("run_id", "step_id", "attempt", "token")}
    assert api.post("/api/work/keep", json=mine).json() == {"yours": True}
    assert api.post("/api/work/done", json={**mine, "token": 99, "output": "stale"}).json() == {"saved": False}
    assert api.post("/api/work/done", json={**mine, "output": "x" * 1_000_001}).status_code == 422
    assert api.post("/api/work/done", json={**mine, "output": "ok"}).json() == {"saved": True}
    assert api.post("/api/work/failed", json={**mine, "error": "late"}).json() == {"saved": False}
    assert api.get(f"/api/runs/{run_id}").json()["steps"][0]["output"] == "ok"


def test_checking_a_workflow_does_not_save_it(api):
    assert api.post("/api/workflows/check", json=FLOW).status_code == 200
    assert api.get("/api/workflows").json() == []


def test_schedules_and_numbers(api):
    api.post("/api/workflows", json=FLOW)
    new = {"name": "daily", "workflow": "flow", "cron": "@daily"}
    assert api.post("/api/schedules", json=new).status_code == 201 and api.post("/api/schedules", json=new).status_code == 409
    assert api.get("/api/schedules").json()[0]["name"] == "daily"
    assert api.delete("/api/schedules/daily").status_code == 204 and api.delete("/api/schedules/daily").status_code == 404
    assert api.get("/api/stats").json()["busy_workers"] == 0 and api.get("/api/health").json() == {"ok": True}


def test_the_page_only_loads_its_own_files(api):
    page = api.get("/")
    assert "default-src 'self'" in page.headers["content-security-policy"] and "<script>" not in page.text
    for name in ("styles.css", "icon.svg", "js/main.js", "js/graph.js"):
        assert api.get(f"/web/{name}").status_code == 200
