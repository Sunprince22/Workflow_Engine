"""The web API and the page that shows runs. It has no sign-in yet, so keep it on your own machine."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from .definition import DefinitionError
from .engine import Conflict, Engine, NotFound


class StartRun(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workflow: str
    input: dict[str, Any] = Field(default_factory=dict)
    request_key: str | None = Field(default=None, min_length=1, max_length=200)


def create_app(engine: Engine) -> FastAPI:
    app = FastAPI(title="Workflow Engine", docs_url=None, redoc_url=None)

    def problem(status: int):
        async def handler(_: Request, error: Exception) -> JSONResponse:
            return JSONResponse({"error": str(error)}, status_code=status)
        return handler

    app.add_exception_handler(DefinitionError, problem(422))
    app.add_exception_handler(NotFound, problem(404))
    app.add_exception_handler(Conflict, problem(409))

    @app.get("/", include_in_schema=False)
    def page() -> FileResponse:
        return FileResponse(Path(__file__).parent / "web" / "index.html")

    @app.get("/api/workflows")
    def workflows():
        return engine.workflows()

    @app.post("/api/workflows", status_code=201)
    def register(definition: dict[str, Any]):
        return engine.register(definition)

    @app.get("/api/runs")
    def runs(limit: int = Query(50, ge=1, le=500)):
        return engine.runs(limit)

    @app.post("/api/runs", status_code=201)
    def start(body: StartRun):
        return {"id": engine.start(body.workflow, body.input, body.request_key)}

    @app.get("/api/runs/{run_id}")
    def run(run_id: str):
        return engine.run(run_id)

    @app.post("/api/runs/{run_id}/cancel")
    def cancel(run_id: str):
        engine.cancel(run_id)
        return engine.run(run_id)

    @app.post("/api/runs/{run_id}/retry")
    def retry(run_id: str):
        engine.retry(run_id)
        return engine.run(run_id)

    return app
