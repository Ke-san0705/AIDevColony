"""Trusted execution admission. The runner owns the lifetime of each reservation."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import uuid4

from backend.event_store import EventStore
from backend.events import EventDraft, EventType
from backend.policy import Operation, PolicyConfig, PolicyDenied
from backend.state_machine import OrganizationState


class ExecutionStopped(ValueError):
    """The project is not accepting new execution."""


class BudgetExceeded(ValueError):
    """A new reservation would exceed a configured limit."""


@dataclass(frozen=True)
class Reservation:
    reservation_id: str
    deadline: datetime
    cost: Literal["unknown"] = "unknown"


class ExecutionControl:
    """Reserve before dispatch, then release only after the runner has ended.

    Each reservation occupies one concurrent slot and one task in its tick.
    Provider call counts are reserved up front by the trusted runner. Counts
    remain charged on failure and across database reopen. An interrupted owner
    must reconcile its reservation before release so a live run cannot lose
    its slot on restart.
    """

    def __init__(
        self,
        store: EventStore,
        project_id: str,
        policy: PolicyConfig,
        *,
        checkout: Path | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._store = store
        self._project_id = project_id
        self._policy = policy
        self._checkout = checkout
        self._clock = clock

    def reserve(
        self, tick_id: str, operation: Operation, *, provider_calls: int = 0,
    ) -> Reservation:
        if not isinstance(tick_id, str) or not tick_id.strip():
            raise ValueError("tick ID must be nonblank")
        if type(provider_calls) is not int or provider_calls < 0:
            raise ValueError("provider call count must be a nonnegative integer")
        if operation.tool == "provider_call" and provider_calls == 0:
            raise ValueError("a provider operation requires a call reservation")
        policy = self._policy
        with self._store._transaction(write=True) as db:
            project = db.execute(
                "SELECT state, repo_ref FROM projects WHERE project_id = ?", (self._project_id,),
            ).fetchone()
            if project is None:
                raise KeyError("unknown project")
            if project["state"] != OrganizationState.RUNNING:
                raise ExecutionStopped("project is not running")
            if policy.mode == "replay" or operation.repository != project["repo_ref"]:
                raise PolicyDenied("execution is outside the active project")
            policy.authorize(self._project_id, operation, root=self._checkout)

            now = self._clock()
            if now.utcoffset() is None:
                raise ValueError("execution clock must be timezone-aware")
            now = now.astimezone(UTC)
            day = now.date().isoformat()
            scope = (self._project_id, tick_id)
            db.execute(
                """INSERT INTO execution_ticks VALUES (?, ?, ?)
                   ON CONFLICT (project_id, tick_id) DO NOTHING""",
                (*scope, now.timestamp()),
            )
            started = db.execute(
                "SELECT started_at FROM execution_ticks WHERE project_id = ? AND tick_id = ?",
                scope,
            ).fetchone()[0]
            deadline = datetime.fromtimestamp(started + policy.max_tick_seconds, UTC)
            if now >= deadline:
                raise BudgetExceeded("tick deadline reached")

            tasks, tick_calls = db.execute(
                """SELECT COUNT(*), COALESCE(SUM(provider_calls), 0)
                   FROM execution_reservations WHERE project_id = ? AND tick_id = ?""",
                scope,
            ).fetchone()
            daily_calls = db.execute(
                """SELECT COALESCE(SUM(provider_calls), 0) FROM execution_reservations
                   WHERE project_id = ? AND utc_day = ?""",
                (self._project_id, day),
            ).fetchone()[0]
            active = db.execute(
                """SELECT COUNT(*) FROM execution_reservations WHERE project_id = ? AND active = 1""",
                (self._project_id,),
            ).fetchone()[0]

            for exceeded, limit in (
                (active >= policy.max_concurrent_runs, "concurrent runs"),
                (tasks >= policy.max_tasks_per_tick, "tasks per tick"),
                (tick_calls + provider_calls > policy.max_provider_calls_per_tick, "calls per tick"),
                (daily_calls + provider_calls > policy.max_daily_provider_calls, "daily calls"),
            ):
                if exceeded:
                    raise BudgetExceeded(f"{limit} limit reached")

            reservation = Reservation(str(uuid4()), deadline)
            db.execute(
                """INSERT INTO execution_reservations
                   (project_id, reservation_id, tick_id, utc_day, provider_calls)
                   VALUES (?, ?, ?, ?, ?)""",
                (self._project_id, reservation.reservation_id, tick_id, day, provider_calls),
            )
            self._store._append(db, EventDraft(
                schema_version=1,
                event_id=str(uuid4()),
                timestamp=now,
                type=EventType.BUDGET_UPDATED,
                project_id=self._project_id,
                run_id=reservation.reservation_id,
                source="execution_control",
                mode=policy.mode,
                payload={"provider_calls_reserved": provider_calls, "cost": reservation.cost},
            ))
            return reservation

    def release(self, reservation_id: str) -> None:
        """Free a confirmed finished run's slot without refunding call or task counts."""
        with self._store._transaction(write=True) as db:
            db.execute(
                """UPDATE execution_reservations SET active = 0
                   WHERE project_id = ? AND reservation_id = ? AND active = 1""",
                (self._project_id, reservation_id),
            )
