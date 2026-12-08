"""Run one finite, SQLite-only demo tick."""

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from time import monotonic
from uuid import uuid4

from backend.coordinator import Coordinator
from backend.event_store import EventStore, State
from backend.events import Event, EventDraft, EventType
from backend.execution_control import BudgetExceeded, ExecutionControl
from backend.policy import Operation, PolicyConfig, PolicyDenied
from backend.state_machine import OrganizationState, TaskState


class LoopState(StrEnum):
    DISCOVER = "DISCOVER"
    DELIBERATE = "DELIBERATE"
    PLAN = "PLAN"
    IMPLEMENT = "IMPLEMENT"
    VERIFY = "VERIFY"
    REVIEW = "REVIEW"
    INTEGRATE = "INTEGRATE"
    REFLECT = "REFLECT"
    WAITING = "WAITING"


_DEMO_STEPS = (
    (LoopState.IMPLEMENT, TaskState.RUNNING),
    (LoopState.VERIFY, TaskState.VERIFYING),
    (LoopState.REVIEW, TaskState.REVIEWING),
    (LoopState.INTEGRATE, TaskState.INTEGRATING),
    (LoopState.REFLECT, TaskState.SUCCEEDED),
)


@dataclass(frozen=True)
class TickSummary:
    tick_id: str
    state: LoopState
    reason: str
    processed: int
    recovered: int
    checkpoint_sequence: int


def reduce_tick(state: State, event: Event) -> State:
    """Project the latest tick summary for the local CLI."""
    if event.type == EventType.RUN_CHECKPOINTED and event.source == "tick":
        return {**state, "tick": event.payload}
    return state


def tick(store: EventStore, project_id: str, agent_id: str, policy: PolicyConfig) -> TickSummary:
    """Advance admitted demo tasks without external effects.

    The SQLite transaction is the recovery boundary. A killed process leaves
    neither a partial mock task nor an orphaned budget reservation.
    """
    if policy.mode != "demo":
        raise PolicyDenied("the P1 tick requires demo mode")

    tick_id = str(uuid4())
    deadline = monotonic() + policy.max_tick_seconds
    coordinator = Coordinator(store, project_id, mode=policy.mode)
    control = ExecutionControl(store, project_id, policy)
    processed = 0
    phases = [LoopState.DISCOVER]
    reason = "task_limit"
    state = LoopState.DISCOVER

    with store._atomic_write() as db:
        organization = coordinator._organization_state(db)
        project = db.execute(
            "SELECT repo_ref, default_branch FROM projects WHERE project_id = ?", (project_id,),
        ).fetchone()
        operation = Operation(project["repo_ref"], project["default_branch"], "provider_call")
        policy.authorize(project_id, operation, root=None)
        recovered = len(coordinator.recover_expired())

        for index in range(policy.max_tasks_per_tick):
            if organization != OrganizationState.RUNNING:
                reason = "project_inactive"
                break
            if monotonic() >= deadline:
                reason = "time_limit"
                break
            candidate = coordinator._next_candidate(
                db, (TaskState.PROPOSED, TaskState.READY, TaskState.RETRY_WAIT),
            )
            if candidate is None:
                reason = "no_candidate"
                state = LoopState.WAITING
                phases.append(state)
                break

            agent = db.execute(
                "SELECT provider FROM agents WHERE project_id = ? AND agent_id = ?",
                (project_id, agent_id),
            ).fetchone()
            if agent is None or agent["provider"] != "mock":
                raise PolicyDenied("the P1 tick requires a registered mock agent")

            # Charge the simulated operation through the same admission gate.
            try:
                reservation = control.reserve(tick_id, operation, provider_calls=1)
            except BudgetExceeded:
                reason = "budget_limit"
                break

            key = f"tick:{tick_id}:{index}"
            phases.extend((LoopState.DELIBERATE, LoopState.PLAN))
            if candidate["state"] != TaskState.READY:
                coordinator.transition_task(
                    candidate["task_id"], TaskState.READY, idempotency_key=f"{key}:ready",
                )
            ttl = reservation.deadline - datetime.now(UTC)
            if ttl.total_seconds() <= 0:
                raise BudgetExceeded("tick deadline reached before claim")
            lease = coordinator.claim_next(agent_id, ttl=ttl, idempotency_key=f"{key}:claim")
            assert lease is not None and lease.task_id == candidate["task_id"]
            for phase, target in _DEMO_STEPS:
                if monotonic() >= deadline:
                    raise BudgetExceeded("tick deadline reached while processing a demo task")
                coordinator.transition_task(
                    lease.task_id, target, agent_id=lease.agent_id,
                    fencing_token=lease.fencing_token, idempotency_key=f"{key}:{phase}",
                )
                phases.append(phase)
            control.release(reservation.reservation_id)
            processed += 1
            state = LoopState.REFLECT

        event = store.append(EventDraft(
            schema_version=1, event_id=str(uuid4()), timestamp=datetime.now(UTC),
            project_id=project_id, correlation_id=tick_id, type=EventType.RUN_CHECKPOINTED,
            source="tick", mode=policy.mode,
            payload={
                "state": state, "reason": reason, "processed": processed, "recovered": recovered,
                "simulation": True, "phases": list(dict.fromkeys(phases)),
            },
        ))
        snapshot = store.checkpoint(project_id)
        assert snapshot.sequence == event.sequence

    return TickSummary(tick_id, state, reason, processed, recovered, snapshot.sequence)
