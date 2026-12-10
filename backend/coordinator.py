"""Project-scoped task arbitration for trusted backend callers."""

import json
import sqlite3
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Literal, cast
from uuid import uuid4

from pydantic import JsonValue, TypeAdapter

from backend.event_store import EventStore
from backend.events import Event, EventDraft, EventMode, EventType, NonBlank
from backend.execution_control import ExecutionControl, ExecutionStopped
from backend.state_machine import (
    LEASED_TASK_STATES,
    InvalidTransition,
    OrganizationState,
    TaskState,
    require_organization_transition,
    require_task_transition,
)

_IDENTIFIER = TypeAdapter(NonBlank, config={"hide_input_in_errors": True})


class IdempotencyConflict(ValueError):
    """The same operation key was supplied for a different request."""


class StaleLease(ValueError):
    """The worker lacks the current, unexpired lease."""


@dataclass(frozen=True)
class Lease:
    task_id: str
    agent_id: str
    fencing_token: int
    expires_at: float  # UTC Unix timestamp


_LEASE = TypeAdapter(Lease)


ReclaimReason = Literal["project_stop", "pause_timeout", "worker_shutdown", "child_group_remaining", "child_interrupted"]


class Coordinator:
    """Arbitrate without running jobs or performing external operations.

    Keys identify logical deliveries within a project. A replay returns the
    original result, including an empty claim, without making another write.
    Each new poll needs a new key. The original claim may already have expired
    when returned on replay, so every worker update rechecks the fencing token.
    """

    def __init__(
        self,
        store: EventStore,
        project_id: str,
        *,
        mode: EventMode = "demo",
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._store = store
        self._project_id = _IDENTIFIER.validate_python(project_id)
        self._mode = TypeAdapter(EventMode).validate_python(mode)
        self._clock = clock

    def _now(self) -> datetime:
        now = self._clock()
        if now.utcoffset() is None:
            raise ValueError("Coordinator clock must be timezone-aware")
        return now

    def _once[Result: JsonValue](
        self,
        key: str,
        request: list[JsonValue],
        operation: Callable[[sqlite3.Connection], Result],
        *,
        requires_running: bool = False,
    ) -> Result:
        key = _IDENTIFIER.validate_python(key)
        digest = sha256(json.dumps(request, allow_nan=False).encode()).hexdigest()
        with self._store._transaction(write=True) as db:
            if requires_running and self._organization_state(db) != OrganizationState.RUNNING:
                raise ExecutionStopped("project is not running")
            previous = db.execute(
                """SELECT request_digest, result FROM coordinator_operations
                   WHERE project_id = ? AND idempotency_key = ?""",
                (self._project_id, key),
            ).fetchone()
            if previous is not None:
                if previous["request_digest"] != digest:
                    raise IdempotencyConflict("idempotency key already used for a different request")
                return cast(Result, json.loads(previous["result"]))
            result = operation(db)
            db.execute(
                """INSERT INTO coordinator_operations
                   (project_id, idempotency_key, request_digest, result) VALUES (?, ?, ?, ?)""",
                (self._project_id, key, digest, json.dumps(result, allow_nan=False)),
            )
            return result

    def _event(
        self,
        db: sqlite3.Connection,
        now: datetime,
        event_type: EventType,
        payload: dict[str, JsonValue],
        *,
        task_id: str | None = None,
        agent_id: str | None = None,
    ) -> None:
        self._store._append(db, EventDraft(
            schema_version=1,
            event_id=str(uuid4()),
            timestamp=now,
            type=event_type,
            project_id=self._project_id,
            task_id=task_id,
            agent_id=agent_id,
            source="coordinator",
            mode=self._mode,
            payload=payload,
        ))

    def propose_task(
        self,
        task_id: str,
        *,
        dedupe_key: str,
        dependencies: tuple[str, ...] = (),
        criteria: tuple[str, ...] = (),
    ) -> str:
        """Return the first task registered for this project and dedupe key."""
        task_id = _IDENTIFIER.validate_python(task_id)
        dedupe_key = _IDENTIFIER.validate_python(dedupe_key)
        dependencies = tuple(_IDENTIFIER.validate_python(item) for item in dependencies)
        if task_id in dependencies:
            raise ValueError("a task cannot depend on itself")
        with self._store._transaction(write=True) as db:
            existing = db.execute(
                """SELECT task_id FROM task_deduplication
                   WHERE project_id = ? AND dedupe_key = ?""",
                (self._project_id, dedupe_key),
            ).fetchone()
            if existing is not None:
                return existing["task_id"]
            db.execute(
                """INSERT INTO tasks (project_id, task_id, dependencies, criteria, state)
                   VALUES (?, ?, ?, ?, ?)""",
                (self._project_id, task_id, json.dumps(dependencies),
                 json.dumps(criteria), TaskState.PROPOSED),
            )
            db.execute(
                """INSERT INTO task_deduplication (project_id, dedupe_key, task_id)
                   VALUES (?, ?, ?)""",
                (self._project_id, dedupe_key, task_id),
            )
            self._event(db, self._now(), EventType.TASK_PROPOSED,
                        {"state": TaskState.PROPOSED}, task_id=task_id)
            return task_id

    def _organization_state(self, db: sqlite3.Connection) -> OrganizationState:
        row = db.execute(
            "SELECT state FROM projects WHERE project_id = ?", (self._project_id,),
        ).fetchone()
        if row is None:
            raise KeyError("unknown project")
        return OrganizationState(row["state"])

    def transition_organization(
        self, target: OrganizationState, *, idempotency_key: str,
    ) -> OrganizationState:
        target = OrganizationState(target)

        def transition(db: sqlite3.Connection) -> str:
            current = self._organization_state(db)
            require_organization_transition(current, target)
            db.execute(
                "UPDATE projects SET state = ? WHERE project_id = ?",
                (target, self._project_id),
            )
            event_type = {
                OrganizationState.PAUSED: EventType.SYSTEM_PAUSED,
                OrganizationState.STOPPING: EventType.SYSTEM_PAUSED,
                OrganizationState.DEGRADED: EventType.SYSTEM_DEGRADED,
            }.get(target)
            if target == OrganizationState.RUNNING and current != OrganizationState.IDLE:
                event_type = EventType.SYSTEM_RESUMED
            if event_type is not None:
                self._event(db, self._now(), event_type, {"from": current, "to": target})
            return target

        return OrganizationState(self._once(idempotency_key, ["organization", target], transition))

    def record_state_sync_conflict(self) -> None:
        """Close admission and audit an unexpected writer on the state branch."""
        with self._store._atomic_write() as db:
            current = self._organization_state(db)
            previous = db.execute(
                """SELECT json_extract(payload, '$.reason') FROM events
                   WHERE project_id = ? AND type = ? ORDER BY sequence DESC LIMIT 1""",
                (self._project_id, EventType.SYSTEM_DEGRADED),
            ).fetchone()
            if current != OrganizationState.DEGRADED or previous is None or previous[0] != "state_sync_conflict":
                db.execute("UPDATE projects SET state = ? WHERE project_id = ?",
                           (OrganizationState.DEGRADED, self._project_id))
                self._event(db, self._now(), EventType.SYSTEM_DEGRADED, {
                    "from": current, "to": OrganizationState.DEGRADED, "reason": "state_sync_conflict",
                })
            self._store.checkpoint(self._project_id)

    def project_command(
        self, command: Literal["pause", "resume", "stop", "set_goal"],
        *, idempotency_key: str, goal: str | None = None,
    ) -> Event:
        """Commit the admission flag or goal together with its v1 audit event."""

        def apply(db: sqlite3.Connection) -> dict[str, JsonValue]:
            current = self._organization_state(db)
            target = current
            payload: dict[str, JsonValue] = {"command": command}
            if command == "set_goal":
                if goal is None:
                    raise ValueError("set_goal requires a goal")
                db.execute("UPDATE projects SET goal = ? WHERE project_id = ?",
                           (goal, self._project_id))
                payload["goal"] = goal
                event_type = EventType.RUN_CHECKPOINTED
            else:
                target, intermediate, event_type = {
                    "pause": (OrganizationState.PAUSED, OrganizationState.PAUSING, EventType.SYSTEM_PAUSED),
                    "resume": (OrganizationState.RUNNING, None, EventType.SYSTEM_RESUMED),
                    "stop": (OrganizationState.STOPPED, OrganizationState.STOPPING, EventType.SYSTEM_PAUSED),
                }[command]
                if current != target:
                    if current in (OrganizationState.BUDGET_EXHAUSTED, OrganizationState.DEGRADED):
                        raise InvalidTransition("project requires recovery before changing its admission state")
                    if intermediate is not None and current != intermediate:
                        require_organization_transition(current, intermediate)
                        require_organization_transition(intermediate, target)
                    else:
                        require_organization_transition(current, target)
                    db.execute("UPDATE projects SET state = ? WHERE project_id = ?",
                               (target, self._project_id))
                payload.update({"from": current, "to": target})

            latest = db.execute(
                "SELECT mode FROM events WHERE project_id = ? ORDER BY sequence DESC LIMIT 1",
                (self._project_id,),
            ).fetchone()
            event = self._store._append(db, EventDraft(
                schema_version=1,
                event_id=str(uuid4()),
                timestamp=self._now(),
                type=event_type,
                project_id=self._project_id,
                source="local_operator",
                mode=latest["mode"] if latest else self._mode,
                payload=payload,
            ))
            return event.model_dump(mode="json")

        result = self._once(idempotency_key, ["project_command", command, goal], apply)
        return Event.model_validate(result)

    def _next_candidate(
        self, db: sqlite3.Connection, states: tuple[TaskState, ...], *, task_id: str | None = None,
    ) -> sqlite3.Row | None:
        return db.execute(
            """SELECT task.task_id, task.state FROM tasks AS task
               WHERE task.project_id = ? AND task.state IN (SELECT value FROM json_each(?))
                 AND (? IS NULL OR task.task_id = ?)
                 AND task.lease IS NULL
                 AND json_type(task.dependencies) = 'array'
                 AND NOT EXISTS (
                     SELECT 1 FROM json_each(task.dependencies) AS dependency
                     WHERE NOT EXISTS (
                         SELECT 1 FROM tasks AS prerequisite
                         WHERE prerequisite.project_id = task.project_id
                           AND prerequisite.task_id = dependency.value
                           AND prerequisite.state = ?
                     )
                 )
               ORDER BY task.task_id LIMIT 1""",
            (self._project_id, json.dumps(states), task_id, task_id, TaskState.SUCCEEDED),
        ).fetchone()

    def claim_next(
        self, agent_id: str, *, ttl: timedelta, idempotency_key: str, task_id: str | None = None,
    ) -> Lease | None:
        """Claim one eligible task in task ID order and allocate its next fence."""
        agent_id = _IDENTIFIER.validate_python(agent_id)
        if task_id is not None:
            task_id = _IDENTIFIER.validate_python(task_id)
        if ttl <= timedelta(0):
            raise ValueError("lease TTL must be positive")

        def claim(db: sqlite3.Connection) -> dict[str, JsonValue] | None:
            if self._organization_state(db) != OrganizationState.RUNNING:
                return None
            if db.execute(
                "SELECT 1 FROM agents WHERE project_id = ? AND agent_id = ?",
                (self._project_id, agent_id),
            ).fetchone() is None:
                raise KeyError("unknown agent")
            row = self._next_candidate(db, (TaskState.READY,), task_id=task_id)
            if row is None:
                return None

            require_task_transition(TaskState.READY, TaskState.CLAIMED)
            now = self._now()
            claimed_id = row["task_id"]
            generation = db.execute(
                """INSERT INTO task_fences (project_id, task_id, generation) VALUES (?, ?, 1)
                   ON CONFLICT (project_id, task_id) DO UPDATE SET generation = generation + 1
                   RETURNING generation""",
                (self._project_id, claimed_id),
            ).fetchone()[0]
            if type(generation) is not int:
                raise OverflowError("fencing generation exhausted")
            lease = Lease(claimed_id, agent_id, generation, (now + ttl).timestamp())
            db.execute(
                """UPDATE tasks SET state = ?, assignee = ?, attempts = attempts + 1, lease = ?
                   WHERE project_id = ? AND task_id = ?""",
                (TaskState.CLAIMED, agent_id, json.dumps(asdict(lease)), self._project_id, claimed_id),
            )
            self._event(db, now, EventType.TASK_CLAIMED,
                        {"from": TaskState.READY, "to": TaskState.CLAIMED},
                        task_id=claimed_id, agent_id=agent_id)
            return asdict(lease)

        request: list[JsonValue] = ["claim", agent_id, str(ttl)]
        if task_id is not None:
            request.append(task_id)
        result = self._once(idempotency_key, request, claim)
        return None if result is None else _LEASE.validate_python(result)

    def _set_task_state(
        self,
        db: sqlite3.Connection,
        task_id: str,
        current: TaskState,
        target: TaskState,
        now: datetime,
        *,
        agent_id: str | None = None,
        expired: bool = False,
    ) -> None:
        require_task_transition(current, target)
        if target in LEASED_TASK_STATES:
            db.execute(
                "UPDATE tasks SET state = ? WHERE project_id = ? AND task_id = ?",
                (target, self._project_id, task_id),
            )
        else:
            db.execute(
                """UPDATE tasks SET state = ?, lease = NULL, assignee = NULL
                   WHERE project_id = ? AND task_id = ?""",
                (target, self._project_id, task_id),
            )
        payload: dict[str, JsonValue] = {"from": current, "to": target}
        if expired:
            payload["reason"] = "lease_expired"
        self._event(db, now, EventType.TASK_STATE_CHANGED, payload,
                    task_id=task_id, agent_id=agent_id)

    def transition_task(
        self,
        task_id: str,
        target: TaskState,
        *,
        idempotency_key: str,
        agent_id: str | None = None,
        fencing_token: int | None = None,
    ) -> TaskState:
        """Change task state, requiring the current owner and fence for leased tasks."""
        task_id = _IDENTIFIER.validate_python(task_id)
        target = TaskState(target)
        if agent_id is not None:
            agent_id = _IDENTIFIER.validate_python(agent_id)
        if fencing_token is not None and (type(fencing_token) is not int or fencing_token < 1):
            raise StaleLease("invalid fencing token")

        def transition(db: sqlite3.Connection) -> str:
            row = db.execute(
                "SELECT state, lease FROM tasks WHERE project_id = ? AND task_id = ?",
                (self._project_id, task_id),
            ).fetchone()
            if row is None:
                raise KeyError("unknown task")
            current = TaskState(row["state"])
            now = self._now()
            if current in LEASED_TASK_STATES or agent_id is not None or fencing_token is not None:
                lease = _LEASE.validate_json(row["lease"]) if row["lease"] is not None else None
                if (lease is None or lease.expires_at <= now.timestamp()
                        or lease.agent_id != agent_id or lease.fencing_token != fencing_token):
                    raise StaleLease("task update requires the current unexpired lease")
            if target == TaskState.CLAIMED or (current, target) == (TaskState.CLAIMED, TaskState.READY):
                raise InvalidTransition("claim and lease recovery require arbitration")
            self._set_task_state(db, task_id, current, target, now, agent_id=agent_id)
            return target

        return TaskState(self._once(
            idempotency_key, ["task", task_id, target, agent_id, fencing_token], transition,
            requires_running=target == TaskState.RUNNING,
        ))

    def reconcile_reclaimed_child(
        self, lease: Lease, control: ExecutionControl, reservation_id: str, reason: ReclaimReason,
    ) -> bool:
        """Trusted parent only, after the owned process group has exited and been reaped."""
        with self._store._atomic_write() as db:
            row = db.execute(
                "SELECT state, lease FROM tasks WHERE project_id = ? AND task_id = ?",
                (self._project_id, lease.task_id),
            ).fetchone()
            recovered = (
                row is not None and row["lease"] is not None
                and _LEASE.validate_json(row["lease"]) == lease
            )
            now = self._now()
            if recovered:
                # A stopped owner may have run past its deadline. Match the exact
                # lease even after expiry and leave any replacement lease intact.
                self._set_task_state(db, lease.task_id, TaskState(row["state"]),
                                     TaskState.RETRY_WAIT, now, agent_id=lease.agent_id)
            self._event(
                db, now, EventType.DECISION_MADE,
                {"decision": "child_reclaimed", "reason": reason, "recovered": recovered},
                task_id=lease.task_id, agent_id=lease.agent_id,
            )
            control.release(reservation_id)
            return recovered

    def recover_expired(self) -> list[str]:
        """Release expired leases, including after reopening the database."""
        recovered = []
        with self._store._transaction(write=True) as db:
            now = self._now()
            rows = db.execute(
                """SELECT task_id, state, lease FROM tasks
                   WHERE project_id = ? AND lease IS NOT NULL ORDER BY task_id""",
                (self._project_id,),
            ).fetchall()
            for row in rows:
                lease = _LEASE.validate_json(row["lease"])
                if lease.expires_at > now.timestamp():
                    continue
                current = TaskState(row["state"])
                target = TaskState.READY if current == TaskState.CLAIMED else TaskState.RETRY_WAIT
                self._set_task_state(db, row["task_id"], current, target, now,
                                     agent_id=lease.agent_id, expired=True)
                recovered.append(row["task_id"])
        return recovered
