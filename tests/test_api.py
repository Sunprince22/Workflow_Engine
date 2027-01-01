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


def test_the_page_is_served(api):
    page = api.get("/")
    assert page.status_code == 200 and "Workflow Engine" in page.text
