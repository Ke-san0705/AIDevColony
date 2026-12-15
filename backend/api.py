"""HTTP API for local observation and project control."""

import asyncio
import sqlite3
from collections.abc import AsyncIterator, Callable
from datetime import UTC, date, datetime
from ipaddress import ip_address
from pathlib import Path
from time import monotonic
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from backend.bridge_monitor import Activity, Monitor
from backend.coordinator import Coordinator, IdempotencyConflict
from backend.discovery import PROJECT as DISCOVERY_PROJECT
from backend.db_version import NewerDatabase
from backend.event_store import MAX_SEQUENCE, EventStore, Snapshot
from backend.events import Event, EventDraft, NonBlank
from backend.projection import ProjectView, project_events
from backend.read_repository import AmbiguousEntity, Entity, ReadRepository
from backend.state_machine import InvalidTransition
from backend.tick import reduce_tick
from backend.wizard import Assignment, Wizard, detect_reviewers

type JsonObject = dict[str, JsonValue]

After = Annotated[int, Query(ge=0, le=MAX_SEQUENCE, description="Exclusive project sequence.")]
LastEventID = Annotated[
    int | None, Header(alias="Last-Event-ID", ge=0, le=MAX_SEQUENCE,
                       description="Resume cursor. Takes precedence over after."),
]
ProjectScope = Annotated[str | None, Query(description="Disambiguate an ID by project.")]

_BATCH_SIZE = 128
_POLL_SECONDS = 0.25
_HEARTBEAT_SECONDS = 15


class Project(BaseModel):
    project_id: str
    repo_ref: str
    goal: str
    policy_id: str | None
    default_branch: str
    state: str


class ProjectCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    command: Literal["pause", "resume", "stop", "set_goal"]
    idempotency_key: Annotated[NonBlank, Field(max_length=128)]
    goal: Annotated[NonBlank, Field(max_length=2048)] | None = None

    @model_validator(mode="after")
    def check_goal(self) -> "ProjectCommand":
        if (self.command == "set_goal") != (self.goal is not None):
            raise ValueError("goal is required only for set_goal")
        if self.goal is not None:
            EventDraft.validate_payload({"goal": self.goal})
        return self


def require_local_command(request: Request) -> None:
    try:
        peer = request.client.host if request.client else ""
        host = urlsplit(str(request.url))
        local = ip_address(peer).is_loopback and host.hostname in {"localhost", "127.0.0.1", "::1"}
    except ValueError:
        local = False
    origin = request.headers.get("origin")
    if not local or (origin is not None and origin != f"{host.scheme}://{host.netloc}"):
        raise HTTPException(403, "Commands require a local, same-origin client.")
    media_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if media_type != "application/json":
        raise HTTPException(415, "Commands require application/json.")


class EventPage(BaseModel):
    events: list[Event]
    next_cursor: int


class Agent(BaseModel):
    provider: str
    model: str
    capabilities: list[JsonValue]
    active_roles: list[JsonValue]
    status: str
    session_ref: str | None


class Task(BaseModel):
    dependencies: list[JsonValue]
    assignee: str | None
    state: str
    criteria: list[JsonValue]
    attempts: int
    lease: JsonObject | None


class Run(BaseModel):
    task_id: str
    base_sha: str | None
    head_sha: str | None
    sandbox_ref: str | None
    status: str
    cost: str | None


class EntityDetail(BaseModel):
    project_id: str
    events: list[Event]


class AgentDetail(EntityDetail):
    agent_id: str
    record: Agent | None


class TaskDetail(EntityDetail):
    task_id: str
    record: Task | None


class RunDetail(EntityDetail):
    run_id: str
    record: Run | None


class Budget(BaseModel):
    project_id: str
    utc_day: date
    provider_calls_reserved: int
    active_runs: int
    limits: JsonObject | None
    consumption: JsonObject | None


class Health(BaseModel):
    status: Literal["ok"]


class Error(BaseModel):
    detail: str


class ValidationIssue(BaseModel):
    loc: list[str | int]
    msg: str
    type: str


class InvalidRequest(BaseModel):
    detail: list[ValidationIssue]


_PROJECT_ERRORS = {
    404: {"model": Error, "description": "Project or entity not found."},
    422: {"model": InvalidRequest, "description": "Request validation failed."},
}
_ENTITY_ERRORS = {
    **_PROJECT_ERRORS,
    409: {"model": Error, "description": "ID exists in multiple projects. Supply project_id."},
}
_UNAVAILABLE = {503: {"model": Error, "description": "Event store unavailable."}}


class EventStream(StreamingResponse):
    media_type = "text/event-stream"


def create_app(db_path: Path, bridge_dir: Path | None = None, *,
               on_exit: Callable[[], None] | None = None) -> FastAPI:
    repository = ReadRepository(db_path)
    store = repository.store
    bridge = Monitor(db_path, bridge_dir)
    app = FastAPI(title="AI Dev Colony API", version="1.0.0")
    router = APIRouter(prefix="/api", responses=_UNAVAILABLE)

    @app.exception_handler(KeyError)
    async def not_found(request: Request, error: KeyError) -> JSONResponse:
        return JSONResponse({"detail": "Project or entity not found."}, status_code=404)

    @app.exception_handler(AmbiguousEntity)
    async def ambiguous(request: Request, error: AmbiguousEntity) -> JSONResponse:
        return JSONResponse({"detail": "ID exists in multiple projects. Supply project_id."}, status_code=409)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, error: RequestValidationError) -> JSONResponse:
        issues = [
            ValidationIssue(loc=item["loc"], msg=item["msg"], type=item["type"])
            for item in error.errors()
        ]
        return JSONResponse(InvalidRequest(detail=issues).model_dump(), status_code=422)

    @app.exception_handler(NewerDatabase)
    async def needs_update(request: Request, error: NewerDatabase) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=503)

    @app.exception_handler(sqlite3.Error)
    async def unavailable(request: Request, error: sqlite3.Error) -> JSONResponse:
        return JSONResponse({"detail": "Event store unavailable."}, status_code=503)

    @app.get("/healthz")
    def health() -> Health:
        return Health(status="ok")

    @app.get("/readyz", responses=_UNAVAILABLE)
    def ready() -> Health:
        repository.check_ready()
        return Health(status="ok")

    @router.get("/projects", response_model=list[Project])
    def projects() -> list[dict]:
        return repository.projects()

    @router.get("/projects/{id}/snapshot", responses=_PROJECT_ERRORS)
    def snapshot(id: NonBlank) -> Snapshot:
        return store.rebuild(id)

    @router.get("/projects/{id}/snapshot/ui", responses=_PROJECT_ERRORS)
    def ui_snapshot(
        id: NonBlank,
        through: Annotated[int, Query(ge=0, le=MAX_SEQUENCE,
                                      description="Inclusive project sequence.")] = MAX_SEQUENCE,
    ) -> ProjectView:
        repository.require_project(id)
        view = project_events(store.read(id, through=through))
        view.project_id = id
        return view

    @router.get("/projects/{id}/bridge", responses=_PROJECT_ERRORS)
    def bridge_activity(id: NonBlank) -> dict[str, Activity]:
        repository.require_project(id)
        return bridge.activity() if id == DISCOVERY_PROJECT else {}

    @router.post(
        "/projects/{id}/commands",
        dependencies=[Depends(require_local_command)],
        responses={
            **_PROJECT_ERRORS,
            403: {"model": Error, "description": "Client or origin is not local."},
            409: {"model": Error, "description": "Conflicting key or organization state."},
            415: {"model": Error, "description": "Content type must be application/json."},
        },
    )
    def command(id: NonBlank, body: ProjectCommand) -> Event:
        """Apply a local command and return its persisted audit event."""
        repository.require_project(id)
        writer = EventStore(store.path, reduce_tick)
        try:
            return Coordinator(writer, id).project_command(**body.model_dump())
        except (IdempotencyConflict, InvalidTransition) as error:
            raise HTTPException(409, str(error)) from error

    def event_page(project_id: str, after: int) -> EventPage:
        repository.require_project(project_id)
        events = store.read(project_id, after=after)
        return EventPage(events=events, next_cursor=events[-1].sequence if events else after)

    @router.get("/projects/{id}/events", responses=_PROJECT_ERRORS)
    def events(id: NonBlank, after: After = 0) -> EventPage:
        return event_page(id, after)

    @router.get("/projects/{id}/timeline", responses=_PROJECT_ERRORS)
    def timeline(id: NonBlank, after: After = 0) -> EventPage:
        """Read timeline entries in replay order, including all event types."""
        return event_page(id, after)

    @router.get(
        "/projects/{id}/events/stream",
        response_class=EventStream,
        responses={
            **_PROJECT_ERRORS,
            200: {
                "description": "SSE frames with sequence in id and one v1 Event as JSON in data.",
                "content": {"text/event-stream": {"schema": {"type": "string"}}},
            },
        },
    )
    def stream(id: NonBlank, after: After = 0, last_event_id: LastEventID = None) -> EventStream:
        repository.require_project(id)
        cursor = after if last_event_id is None else last_event_id
        first_batch = store.read(id, after=cursor, limit=_BATCH_SIZE)

        async def frames() -> AsyncIterator[str]:
            current = cursor
            batch = first_batch
            heartbeat = monotonic()
            yield ": connected\n\n"
            while True:
                for event in batch:
                    current = event.sequence
                    yield f"id: {current}\ndata: {event.model_dump_json()}\n\n"
                if batch:
                    heartbeat = monotonic()
                else:
                    if monotonic() - heartbeat >= _HEARTBEAT_SECONDS:
                        yield ": keep-alive\n\n"
                        heartbeat = monotonic()
                    await asyncio.sleep(_POLL_SECONDS)
                try:
                    batch = await run_in_threadpool(store.read, id, after=current, limit=_BATCH_SIZE)
                except sqlite3.Error:
                    # The HTTP response has started. Close so EventSource can resume.
                    return

        return EventStream(frames(), headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @router.get("/agents/{id}", response_model=AgentDetail, responses=_ENTITY_ERRORS)
    def agent(id: str, project_id: ProjectScope = None) -> dict:
        return repository.entity(Entity.AGENT, id, project_id)

    @router.get("/tasks/{id}", response_model=TaskDetail, responses=_ENTITY_ERRORS)
    def task(id: str, project_id: ProjectScope = None) -> dict:
        return repository.entity(Entity.TASK, id, project_id)

    @router.get("/runs/{id}", response_model=RunDetail, responses=_ENTITY_ERRORS)
    def run(id: str, project_id: ProjectScope = None) -> dict:
        return repository.entity(Entity.RUN, id, project_id)

    @router.get("/projects/{id}/budget", response_model=Budget, responses=_PROJECT_ERRORS)
    def budget(id: NonBlank) -> dict:
        return repository.budget(id, datetime.now(UTC).date().isoformat())

    app.include_router(router)
    # PyInstaller sets __file__ under the extraction root; mirror the source layout.
    dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
    if on_exit is not None:
        wizard = Wizard(db_path)
        local = [Depends(require_local_command)]

        @app.post("/api/desktop/settings", dependencies=local)
        def settings():
            return wizard.settings()

        @app.post("/api/desktop/detect", dependencies=local)
        def detect():
            return list(detect_reviewers())

        @app.post("/api/desktop/practice", dependencies=local)
        def practice(body: Assignment):
            return wizard.run(body)

        page = (dist / "index.html").read_text(encoding="utf-8")

        @app.get("/", include_in_schema=False)
        def desktop_page() -> HTMLResponse:
            return HTMLResponse(page.replace("<head>", '<head><meta name="adc-desktop" content="1">'),
                                headers={"Cache-Control": "no-store"})

        @app.post("/api/desktop/exit", dependencies=[Depends(require_local_command)])
        async def exit_app():
            on_exit()
            return {"stopping": True}

    elif (dist / "index.html").is_file():
        @app.get("/", include_in_schema=False)
        def frontend() -> FileResponse:
            return FileResponse(dist / "index.html")

    if (dist / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="frontend-assets")
    return app
