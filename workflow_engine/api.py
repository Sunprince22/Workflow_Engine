"""The web API and the page that shows runs."""
from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .definition import validate
from .engine import Engine
from .errors import Conflict, DefinitionError, NotFound
from .models import Claim

WEB = Path(__file__).parent / "web"


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StartRun(Body):
    workflow: str
    input: dict[str, Any] = Field(default_factory=dict)
    request_key: str | None = Field(default=None, min_length=1, max_length=200)


class NewSchedule(Body):
    name: str
    workflow: str
    cron: str
    input: dict[str, Any] = Field(default_factory=dict)


class AskForWork(Body):
    worker: str = Field(min_length=1, max_length=100)
    tasks: list[str] = Field(min_length=1, max_length=200)
    lease_seconds: float = Field(default=10, ge=1, le=3600)


class MyStep(Body):
    """Says which step a remote worker is holding. The token proves it is still the right one."""
    run_id: str
    step_id: str
    attempt: int
    token: int

    def claim(self) -> Claim:
        return Claim(self.run_id, self.step_id, "", None, self.attempt, self.token, 0)


class KeepStep(MyStep):
    lease_seconds: float = Field(default=10, ge=1, le=3600)


class StepDone(MyStep):
    output: Any = None


class StepFailed(MyStep):
    error: str = Field(max_length=10_000)


def create_app(engine: Engine) -> FastAPI:
    app = FastAPI(title="Workflow Engine", docs_url=None, redoc_url=None)

    def allow(*roles: str):
        def check(request: Request) -> None:
            kind, _, key = request.headers.get("authorization", "").partition(" ")
            role = engine.role_for(key if kind.lower() == "bearer" else None)
            if role is None:
                raise PermissionError("sign in with a key")
            if role not in roles:
                raise PermissionError(f"a {role} key cannot do this")
            request.state.role = role
        return Depends(check)

    look, work, change = allow("viewer", "operator"), allow("worker", "operator"), allow("operator")

    def problem(status: int):
        async def handler(_: Request, error: Exception) -> JSONResponse:
            return JSONResponse({"error": str(error.args[0] if error.args else error)}, status_code=status)
        return handler

    async def refused(_: Request, error: Exception) -> JSONResponse:
        return JSONResponse({"error": str(error)}, status_code=401 if str(error) == "sign in with a key" else 403)

    app.add_exception_handler(DefinitionError, problem(422))
    app.add_exception_handler(NotFound, problem(404))
    app.add_exception_handler(Conflict, problem(409))
    app.add_exception_handler(PermissionError, refused)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # Another website open in the same browser must not be able to press our buttons.
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD") and origin and urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"error": "this request came from another website"}, status_code=403)
        answer = await call_next(request)
        answer.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        answer.headers["X-Content-Type-Options"] = "nosniff"
        answer.headers["Cache-Control"] = "no-cache"
        return answer

    @app.get("/", include_in_schema=False)
    def page() -> FileResponse:
        return FileResponse(WEB / "index.html")

    app.mount("/web", StaticFiles(directory=WEB), name="web")

    @app.get("/api/health")
    def health():
        engine.stats()
        return {"ok": True}

    # ---- workflows

    @app.get("/api/workflows", dependencies=[look])
    def workflows():
        return engine.workflows()

    @app.post("/api/workflows", status_code=201, dependencies=[change])
    def register(definition: dict[str, Any]):
        return engine.register(definition)

    @app.post("/api/workflows/check", dependencies=[look])
    def check(definition: dict[str, Any]):
        """Say whether a workflow is valid, without saving it."""
        return validate(definition)

    # ---- runs

    @app.get("/api/runs", dependencies=[look])
    def runs(limit: int = Query(50, ge=1, le=500), status: str | None = None, workflow: str | None = None):
        return engine.runs(limit, status, workflow)

    @app.post("/api/runs", status_code=201, dependencies=[change])
    def start(body: StartRun):
        return {"id": engine.start(body.workflow, body.input, body.request_key)}

    @app.get("/api/runs/{run_id}", dependencies=[look])
    def run(run_id: str):
        return engine.run(run_id)

    @app.post("/api/runs/{run_id}/cancel", dependencies=[change])
    def cancel(run_id: str):
        engine.cancel(run_id)
        return engine.run(run_id)

    @app.post("/api/runs/{run_id}/retry", dependencies=[change])
    def retry(run_id: str):
        engine.retry(run_id)
        return engine.run(run_id)

    @app.get("/api/stats", dependencies=[look])
    def stats():
        return engine.stats()

    # ---- schedules

    @app.get("/api/schedules", dependencies=[look])
    def schedules():
        return engine.schedules()

    @app.post("/api/schedules", status_code=201, dependencies=[change])
    def add_schedule(body: NewSchedule):
        return engine.add_schedule(body.name, body.workflow, body.cron, body.input)

    @app.delete("/api/schedules/{name}", status_code=204, dependencies=[change])
    def remove_schedule(name: str):
        engine.remove_schedule(name)

    # ---- work, for workers on other computers or in other languages

    @app.post("/api/work/claim", dependencies=[work])
    def claim(body: AskForWork):
        """A step to do, or an empty answer (204) when there is nothing."""
        step = engine.claim(body.worker, body.tasks, body.lease_seconds)
        return Response(status_code=204) if step is None else {**vars(step), "key": step.key}

    @app.post("/api/work/keep", dependencies=[work])
    def keep(body: KeepStep):
        return {"yours": engine.heartbeat(body.claim(), body.lease_seconds)}

    @app.post("/api/work/done", dependencies=[work])
    def done(body: StepDone):
        try:
            return {"saved": engine.complete(body.claim(), body.output)}
        except ValueError as problem:
            raise DefinitionError(str(problem)) from None

    @app.post("/api/work/failed", dependencies=[work])
    def failed(body: StepFailed):
        return {"saved": engine.fail(body.claim(), body.error)}

    return app
