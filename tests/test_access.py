"""Who can do what through the API."""
import pytest
from fastapi.testclient import TestClient

from workflow_engine.api import create_app

FLOW = {"name": "flow", "steps": [{"id": "a", "task": "t"}]}


@pytest.fixture
def api(engine):
    return TestClient(create_app(engine))


def sign(key):
    return {"authorization": f"Bearer {key}"}


def test_each_role_can_do_only_its_own_part(api, engine):
    viewer, worker, operator = (sign(engine.add_key(role, role)) for role in ("viewer", "worker", "operator"))
    tries = {
        "look": lambda h: api.get("/api/runs", headers=h),
        "change": lambda h: api.post("/api/workflows", json=FLOW, headers=h),
        "work": lambda h: api.post("/api/work/claim", json={"worker": "w", "tasks": ["t"]}, headers=h),
    }
    results = {name: [go(h).is_success for h in (viewer, worker, operator)] for name, go in tries.items()}
    assert results == {"look": [True, False, True], "change": [False, False, True], "work": [False, True, True]}


def test_every_data_page_needs_a_key(api, engine):
    engine.add_key("someone", "viewer")
    open_to_all = {"/", "/web", "/api/health", "/openapi.json"}
    for route in api.app.routes:
        if route.path in open_to_all:
            continue
        for method in route.methods - {"HEAD"}:
            path = route.path.replace("{run_id}", "x").replace("{name}", "x")
            assert api.request(method, path).status_code == 401, f"{method} {path} is open"
    assert api.get("/api/runs", headers=sign("wrong")).status_code == 401


def test_a_removed_key_stops_working_and_keys_are_not_stored(api, engine):
    key, _ = engine.add_key("one", "viewer"), engine.add_key("two", "viewer")
    with open(engine.path, "rb") as file:
        assert key.encode() not in file.read()
    assert "fingerprint" not in engine.keys()[0]
    assert api.get("/api/runs", headers=sign(key)).status_code == 200
    engine.remove_key("one")
    assert api.get("/api/runs", headers=sign(key)).status_code == 401


def test_other_websites_cannot_press_our_buttons(api):
    assert api.post("/api/workflows", json=FLOW, headers={"origin": "https://evil.example"}).status_code == 403
    assert api.post("/api/workflows", json=FLOW, headers={"origin": "http://testserver"}).status_code == 201
