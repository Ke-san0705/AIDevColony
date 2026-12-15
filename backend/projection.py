"""Fold one project's ordered v1 event history into a JSON-serializable UI view."""

from collections.abc import Iterable
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field, JsonValue

from backend.events import Event, EventMode, EventType
from backend.state_machine import LEASED_TASK_STATES, OrganizationState, TaskState


class EventSource(BaseModel):
    event_id: str
    mode: EventMode


class Fact[T](EventSource):
    value: T


class Room(StrEnum):
    MEETING = "meeting"
    DEVELOPMENT = "development"
    RESEARCH = "research"
    EXPERIMENT = "experiment"
    LIBRARY = "library"
    VERIFICATION = "verification"
    LOUNGE = "lounge"


class AgentView(EventSource):
    room: Fact[Room]
    role: Fact[str | None] | None = None
    status: Fact[str] | None = None
    provider: Fact[str] | None = None
    model: Fact[str] | None = None
    session_ref: Fact[str] | None = None
    task_ids: list[Fact[str]] = Field(default_factory=list)
    usage: list[Fact[dict[str, JsonValue]]] = Field(default_factory=list)


class TaskView(EventSource):
    state: Fact[TaskState] | None = None
    assignee: Fact[str | None] | None = None
    attempts: Fact[int] | None = None
    evidence: list[Fact[dict[str, JsonValue]]] = Field(default_factory=list)


class DiscussionEntry(EventSource):
    type: EventType
    agent_id: str | None
    fields: dict[str, JsonValue]


class DiscussionView(EventSource):
    task_id: str | None
    correlation_id: str | None
    entries: list[DiscussionEntry] = Field(default_factory=list)


class BudgetView(BaseModel):
    remaining: Fact[JsonValue] | None = None
    consumption: Fact[JsonValue] | None = None
    reservations: list[Fact[dict[str, JsonValue]]] = Field(default_factory=list)


class ProjectView(BaseModel):
    project_id: str | None = None
    agents: dict[str, AgentView] = Field(default_factory=dict)
    tasks: dict[str, TaskView] = Field(default_factory=dict)
    discussions: dict[str, DiscussionView] = Field(default_factory=dict)
    budget: BudgetView = Field(default_factory=BudgetView)
    organization_state: Fact[OrganizationState] | None = None
    goal: Fact[str] | None = None
    activity_state: Fact[str] | None = None
    mode: Fact[EventMode] | None = None
    last_sync_cursor: int = 0
    last_sync_event_id: str | None = None
    last_sync_timestamp: datetime | None = None


_OPERATION_ROOMS = {
    Room.MEETING: ("discuss", "discussion"),
    Room.RESEARCH: ("propose", "plan", "planner", "discover", "research", "search", "read_file"),
    Room.DEVELOPMENT: ("implement", "implementer", "edit", "edit_file", "command", "run_command",
                       "integrate", "worktree_cleanup"),
    Room.EXPERIMENT: ("experiment", "parallel_experiment"),
    Room.VERIFICATION: ("test", "verify", "verification", "review", "reviewer"),
    Room.LIBRARY: ("memory", "memory_lookup", "reflect", "retrospective"),
}
_ROOM_BY_OPERATION = {
    operation: room for room, operations in _OPERATION_ROOMS.items() for operation in operations
}
_ACTIVITY_ROOMS = {
    EventType.EXPERIMENT_COMPLETED: Room.EXPERIMENT,
    EventType.VERIFICATION_COMPLETED: Room.VERIFICATION,
    EventType.TASK_REVIEW_COMPLETED: Room.VERIFICATION,
    EventType.INTEGRATION_COMPLETED: Room.DEVELOPMENT,
}
_TASK_ROOMS = {
    TaskState.VERIFYING: Room.VERIFICATION,
    TaskState.REVIEWING: Room.VERIFICATION,
    TaskState.INTEGRATING: Room.DEVELOPMENT,
}
_LOUNGE_STATUSES = {"idle", "waiting", "blocked", "failed", "error", "degraded", "stopped"}
_ORGANIZATION_STATES = {
    EventType.SYSTEM_PAUSED: OrganizationState.PAUSED,
    EventType.SYSTEM_RESUMED: OrganizationState.RUNNING,
    EventType.SYSTEM_DEGRADED: OrganizationState.DEGRADED,
}
_DISCUSSION_FIELDS = {
    EventType.DISCUSSION_STARTED: ("topic", "reason", "evidence_refs", "participant_ids"),
    EventType.MESSAGE_RECORDED: (
        "summary", "intent", "role", "from_agent_id", "to_agent_id", "evidence_refs",
    ),
    EventType.DECISION_MADE: (
        "decision", "reason", "agreement", "minority_opinion", "minority_opinions",
        "role", "from_agent_id", "to_agent_id", "evidence_refs",
    ),
}
_EVIDENCE_LINKS = ("pr_url", "commit_url", "ci_url", "test_url")
_EVIDENCE_FIELDS = (
    *_EVIDENCE_LINKS, "evidence_refs", "base_sha", "head_sha", "test_sha", "base_digest", "head_digest",
    "verdict", "passed", "decision", "simulation", "exit_code", "attempt",
)


def _fact[T](event: Event, value: T) -> Fact[T]:
    return Fact(value=value, event_id=event.event_id, mode=event.mode)


def _text(value: JsonValue) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def _select(payload: dict[str, JsonValue], keys: tuple[str, ...]) -> dict[str, JsonValue]:
    """Select display fields without passing arbitrary payload objects to the UI."""
    selected = {}
    for key in keys:
        value = payload.get(key)
        if key in ("evidence_refs", "participant_ids", "minority_opinions"):
            if isinstance(value, list) and all(_text(item) is not None for item in value):
                selected[key] = list(value)
        elif key == "summary":
            if _text(value) is not None:
                selected[key] = value
        elif _text(value) is not None or type(value) in (int, float, bool):
            selected[key] = value
    return selected


def _operation_room(value: JsonValue) -> Room | None:
    operation = _text(value)
    return _ROOM_BY_OPERATION.get(operation.lower()) if operation else None


def _agent(view: ProjectView, event: Event, agent_id: str) -> AgentView:
    if agent_id not in view.agents:
        view.agents[agent_id] = AgentView(
            event_id=event.event_id, mode=event.mode, room=_fact(event, Room.LOUNGE),
        )
    return view.agents[agent_id]


def _usage(payload: dict[str, JsonValue]) -> dict[str, JsonValue]:
    usage = payload.get("usage")
    if not isinstance(usage, dict):
        return {}
    fields = _select(usage, ("calls", "cost_usd"))
    for direction in ("input", "output"):
        counts = usage.get(direction)
        if isinstance(counts, dict) and type(counts.get("token_count")) is int:
            fields[direction] = {"token_count": counts["token_count"]}
    return fields


def _update_agent(agent: AgentView, event: Event) -> None:
    kind, payload = event.type, event.payload
    operation_room = _operation_room(payload.get("operation"))
    room = _ACTIVITY_ROOMS.get(kind)

    if kind in (EventType.AGENT_CREATED, EventType.AGENT_ROLE_CHANGED):
        if role := _text(payload.get("role")):
            agent.role = _fact(event, role)
            if kind == EventType.AGENT_ROLE_CHANGED:
                room = operation_room or _operation_room(role)

    if kind in (EventType.AGENT_CREATED, EventType.AGENT_STATUS_CHANGED):
        status = _text(payload.get("to")) or _text(payload.get("status"))
        if status is not None:
            agent.status = _fact(event, status)
            if status.lower() in _LOUNGE_STATUSES:
                room = Room.LOUNGE

    if (kind in (EventType.AGENT_CREATED, EventType.TOOL_COMPLETED, EventType.TASK_REVIEW_COMPLETED)
            or (kind == EventType.TOOL_STARTED and "bridge_request_key" in payload)):
        for field in ("provider", "model", "session_ref"):
            if value := _text(payload.get(field)):
                setattr(agent, field, _fact(event, value))

    if kind in (EventType.TOOL_STARTED, EventType.TOOL_COMPLETED):
        room = operation_room
        if kind == EventType.TOOL_COMPLETED and (usage := _usage(payload)):
            agent.usage.append(_fact(event, usage))
    elif kind == EventType.TASK_CLAIMED:
        room = operation_room or _operation_room(agent.role.value if agent.role else None)
    elif kind == EventType.TASK_STATE_CHANGED:
        state = payload.get("to")
        if isinstance(state, str):
            room = _TASK_ROOMS.get(state)
            if state.lower() in _LOUNGE_STATUSES or state == TaskState.RETRY_WAIT:
                room = Room.LOUNGE
    elif kind == EventType.RUN_CHECKPOINTED:
        if payload.get("state") == "REFLECT":
            room = Room.LIBRARY
        elif payload.get("state") == "WAITING":
            room = Room.LOUNGE

    if room is not None:
        agent.room = _fact(event, room)


def _update_task(task: TaskView, event: Event) -> None:
    kind, payload = event.type, event.payload
    target = {
        EventType.TASK_PROPOSED: TaskState.PROPOSED,
        EventType.TASK_CLAIMED: TaskState.CLAIMED,
    }.get(kind)
    if kind == EventType.TASK_STATE_CHANGED:
        value = payload.get("to")
        if isinstance(value, str) and value in TaskState:
            target = TaskState(value)
    if target is not None:
        task.state = _fact(event, target)
        if kind == EventType.TASK_CLAIMED:
            task.assignee = _fact(event, event.agent_id)
        elif target not in LEASED_TASK_STATES and task.assignee and task.assignee.value:
            task.assignee = _fact(event, None)
        elif target == TaskState.RUNNING and event.agent_id and not (
            task.assignee and task.assignee.value
        ):
            task.assignee = _fact(event, event.agent_id)

    attempts = task.attempts.value if task.attempts else 0
    if kind == EventType.TASK_CLAIMED:
        task.attempts = _fact(event, attempts + 1)
    elif kind in _ACTIVITY_ROOMS or (
        kind in (EventType.TOOL_STARTED, EventType.TOOL_COMPLETED)
        and payload.get("operation") in ("implement", "review")
    ):
        attempt = payload.get("attempt")
        if type(attempt) is int and attempt > attempts:
            task.attempts = _fact(event, attempt)

    fields = _select(payload, _EVIDENCE_FIELDS)
    if fields and (kind in _ACTIVITY_ROOMS or fields.get("evidence_refs") or
                   any(fields.get(key) for key in _EVIDENCE_LINKS)):
        task.evidence.append(_fact(event, fields))


def _record_discussion(
    view: ProjectView, active: dict[tuple[str, str], str], event: Event,
) -> None:
    kind, payload = event.type, event.payload
    explicit_id = _text(payload.get("discussion_id"))
    key = (
        ("discussion", explicit_id) if explicit_id else
        ("correlation", event.correlation_id) if event.correlation_id else
        ("run", event.run_id) if event.run_id else
        ("task", event.task_id) if event.task_id else ("event", event.event_id)
    )
    if kind == EventType.DISCUSSION_STARTED or key not in active:
        active[key] = event.event_id
        view.discussions[event.event_id] = DiscussionView(
            event_id=event.event_id, mode=event.mode,
            task_id=event.task_id, correlation_id=event.correlation_id,
        )
    fields = _select(payload, _DISCUSSION_FIELDS[kind])
    view.discussions[active[key]].entries.append(DiscussionEntry(
        event_id=event.event_id, mode=event.mode, type=kind, agent_id=event.agent_id, fields=fields,
    ))

    if kind in (EventType.DISCUSSION_STARTED, EventType.MESSAGE_RECORDED):
        participants = fields.get("participant_ids")
        for agent_id in participants if isinstance(participants, list) else ():
            _agent(view, event, agent_id).room = _fact(event, Room.MEETING)
        if event.agent_id:
            _agent(view, event, event.agent_id).room = _fact(event, Room.MEETING)


def _update_budget(budget: BudgetView, event: Event) -> None:
    for field in ("remaining", "consumption"):
        if field in event.payload:
            setattr(budget, field, _fact(event, event.payload[field]))
    if fields := _select(event.payload, ("provider_calls_reserved", "cost")):
        budget.reservations.append(_fact(event, fields))


def project_events(events: Iterable[Event]) -> ProjectView:
    """Project a complete history from cursor zero, ignoring identical redeliveries.

    A history belongs to one project and arrives in increasing sequence order.
    Missing facts are unset. Room assignments describe the last recorded context,
    with the lounge as the default for an agent without a recorded destination.
    """
    view = ProjectView()
    seen: dict[str, Event] = {}
    active_discussions: dict[tuple[str, str], str] = {}

    for event in events:
        if event.type not in EventType:
            continue
        if view.project_id is not None and event.project_id != view.project_id:
            raise ValueError("projection requires events from one project")
        if event.event_id in seen and seen[event.event_id] == event:
            continue
        if event.sequence <= view.last_sync_cursor or event.event_id in seen:
            raise ValueError("projection requires increasing sequences and unique event IDs")
        seen[event.event_id] = event
        view.project_id = event.project_id
        view.mode = _fact(event, event.mode)
        view.last_sync_cursor = event.sequence
        view.last_sync_event_id = event.event_id
        view.last_sync_timestamp = event.timestamp

        agent_id = event.agent_id
        if event.type == EventType.AGENT_ROLE_CHANGED:
            agent_id = _text(event.payload.get("to_agent_id")) or agent_id
            previous = _text(event.payload.get("from_agent_id"))
            if previous and previous != agent_id:
                former = _agent(view, event, previous)
                if former.role and former.role.value == _text(event.payload.get("role")):
                    former.role = _fact(event, None)

        if agent_id:
            _update_agent(_agent(view, event, agent_id), event)
        if event.task_id:
            task = view.tasks.get(event.task_id)
            if task is None:
                task = view.tasks[event.task_id] = TaskView(
                    event_id=event.event_id, mode=event.mode,
                )
            _update_task(task, event)
        if event.type in _DISCUSSION_FIELDS:
            _record_discussion(view, active_discussions, event)
        elif event.type == EventType.BUDGET_UPDATED:
            _update_budget(view.budget, event)
        elif event.type in _ORGANIZATION_STATES:
            target = event.payload.get("to")
            state = (OrganizationState(target)
                     if isinstance(target, str) and target in OrganizationState
                     else _ORGANIZATION_STATES[event.type])
            view.organization_state = _fact(event, state)
        elif event.type == EventType.RUN_CHECKPOINTED and event.agent_id is None:
            if event.source == "local_operator" and event.payload.get("command") == "set_goal":
                if goal := _text(event.payload.get("goal")):
                    view.goal = _fact(event, goal)
            if activity_state := _text(event.payload.get("state")):
                view.activity_state = _fact(event, activity_state)

    for task_id, task in view.tasks.items():
        if task.assignee and task.assignee.value:
            view.agents[task.assignee.value].task_ids.append(
                Fact(value=task_id, event_id=task.assignee.event_id, mode=task.assignee.mode)
            )
    return view
