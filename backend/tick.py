"""Run one finite, SQLite-only demo tick."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from time import monotonic
from uuid import uuid4

from backend.coordinator import Coordinator, Lease
from backend.demo import (
    IMPLEMENTER, PLANNER, REVIEWER, candidate_digest, is_seeded_task, read_fixture, record, usage_payload, verify,
)
from backend.demo_types import DemoCandidate
from backend.event_store import EventStore, State
from backend.events import Event, EventDraft, EventType
from backend.execution_control import BudgetExceeded, ExecutionControl
from backend.mock_adapter import DEMO_MODE, MockAdapter
from backend.policy import Operation, PolicyConfig, PolicyDenied
from backend.provider import Review
from backend.roles import record_handoff
from backend.state_machine import OrganizationState, TaskState


class LoopState(StrEnum):
    DISCOVER = "DISCOVER"
    DELIBERATE = "DELIBERATE"
    PLAN = "PLAN"
    IMPLEMENT = "IMPLEMENT"
    VERIFY = "VERIFY"
    REVIEW = "REVIEW"
    REWORK = "REWORK"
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
    mode: str = DEMO_MODE


def reduce_tick(state: State, event: Event) -> State:
    """Project the latest tick summary for the local CLI."""
    if event.type == EventType.RUN_CHECKPOINTED and event.source == "tick":
        return {**state, "tick": event.payload}
    if event.type == EventType.RUN_CHECKPOINTED and event.source == "discovery" and event.mode == "live":
        return {**state, "live_tick": event.payload}
    return state


def run_mock_attempt(
    store: EventStore, coordinator: Coordinator, project_id: str, lease: Lease,
    base: str, *, deadline: float, lease_deadline: datetime, rework_limit: int,
    key: str, tick_id: str, run_id: str, phases: list[LoopState],
    attempt: int, feedback: Review | None, before_implement: Callable[[float], None] | None = None,
    emit: Callable[..., Event], decision_before_transition: bool = False, defer_retry: bool = False,
) -> tuple[LoopState, Review | None, tuple[Event, ...], str]:
    adapter = MockAdapter()
    task_id = lease.task_id
    base_digest = candidate_digest(DemoCandidate(base, ()))

    def timeout() -> float:
        remaining = min(deadline - monotonic(), (lease_deadline - datetime.now(UTC)).total_seconds())
        if remaining <= 0:
            raise BudgetExceeded("tick deadline reached while processing a demo task")
        return remaining

    attempt_key = f"{key}:{attempt}"

    def advance(target: TaskState) -> None:
        timeout()
        coordinator.transition_task(
            task_id, target, agent_id=lease.agent_id, fencing_token=lease.fencing_token,
            idempotency_key=f"{attempt_key}:{target}",
        )

    context = {"task_id": task_id, "run_id": run_id, "correlation_id": tick_id}
    implement_context = {**context, "source": "mock_adapter", "agent_id": lease.agent_id}
    review_context = {**context, "source": "mock_adapter", "agent_id": REVIEWER}

    advance(TaskState.RUNNING)
    phases.append(LoopState.IMPLEMENT)
    emit(store, project_id, EventType.TOOL_STARTED,
           {"operation": "implement", "attempt": attempt + 1}, **implement_context)
    if before_implement is not None:
        before_implement(timeout())
    implementation = adapter.implement(lease.agent_id, task_id, base, feedback, timeout_seconds=timeout())
    candidate = implementation.value
    head_digest = candidate_digest(candidate)
    evidence = {"base_digest": base_digest, "head_digest": head_digest, "attempt": attempt + 1}
    emit(store, project_id, EventType.TOOL_COMPLETED,
           {**evidence, "operation": "implement", "usage": usage_payload(implementation.usage)},
           **implement_context)

    advance(TaskState.VERIFYING)
    phases.append(LoopState.VERIFY)
    verified = verify(task_id, candidate)
    verification = emit(store, project_id, EventType.VERIFICATION_COMPLETED,
                          {**evidence, "passed": verified, "level": "L0", "reason": "mock_adapter"}, **context)
    results = (verification,)
    nominator = PLANNER

    if verified:
        advance(TaskState.REVIEWING)
        phases.append(LoopState.REVIEW)
        emit(store, project_id, EventType.TOOL_STARTED,
               {"operation": "review", **evidence}, **review_context)
        review = adapter.review(REVIEWER, task_id, candidate, timeout_seconds=timeout())
        feedback = review.value
        emit(store, project_id, EventType.TOOL_COMPLETED,
               {"operation": "review", **evidence, "usage": usage_payload(review.usage)},
               **review_context)
        review_event = emit(
            store, project_id, EventType.TASK_REVIEW_COMPLETED,
            {**evidence, "verdict": feedback.verdict, "summary": feedback.summary}, **review_context,
        )
        results += (review_event,)
        nominator = REVIEWER
        if feedback.verdict == "approved":
            advance(TaskState.INTEGRATING)
            phases.append(LoopState.INTEGRATE)
            emit(store, project_id, EventType.INTEGRATION_COMPLETED,
                   {**evidence, "decision": "approved", "simulation": True}, **context)
            advance(TaskState.SUCCEEDED)
            phases.append(LoopState.REFLECT)
            return LoopState.REFLECT, feedback, results, nominator
    else:
        feedback = Review("changes_requested", "Fixture verification failed")

    phases.append(LoopState.REWORK)
    if attempt == rework_limit:
        if not decision_before_transition:
            advance(TaskState.BLOCKED)
        emit(store, project_id, EventType.DECISION_MADE,
             {**evidence, "decision": "blocked", "reason": "rework_limit"}, **context)
        if decision_before_transition:
            advance(TaskState.BLOCKED)
        return LoopState.REWORK, None, results, nominator

    if not defer_retry:
        advance(TaskState.RETRY_WAIT)
    return LoopState.REWORK, feedback, results, nominator


def _run_mock_task(
    store: EventStore, coordinator: Coordinator, project_id: str, lease: Lease,
    base: str, *, deadline: float, lease_deadline: datetime, rework_limit: int,
    key: str, tick_id: str, run_id: str, phases: list[LoopState],
    allow_handoff: bool,
) -> LoopState:
    task_id = lease.task_id
    feedback = None

    def timeout() -> float:
        remaining = min(deadline - monotonic(), (lease_deadline - datetime.now(UTC)).total_seconds())
        if remaining <= 0:
            raise BudgetExceeded("tick deadline reached while processing a demo task")
        return remaining

    for attempt in range(rework_limit + 1):
        attempt_key = f"{key}:{attempt}"
        state, feedback, results, nominator = run_mock_attempt(
            store, coordinator, project_id, lease, base,
            deadline=deadline, lease_deadline=lease_deadline, rework_limit=rework_limit,
            key=key, tick_id=tick_id, run_id=run_id, phases=phases,
            attempt=attempt, feedback=feedback, emit=record,
        )
        if state == LoopState.REFLECT or feedback is None:
            return state

        coordinator.transition_task(task_id, TaskState.READY, idempotency_key=f"{attempt_key}:ready")
        successor = lease.agent_id
        if allow_handoff and successor == IMPLEMENTER:
            successor = PLANNER
            record_handoff(
                store, results, previous=lease.agent_id, successor=successor, nominator=nominator,
            )
        next_lease = coordinator.claim_next(
            successor, ttl=timedelta(seconds=timeout()), idempotency_key=f"{attempt_key}:claim",
        )
        assert next_lease is not None and next_lease.task_id == task_id
        lease = next_lease

    raise AssertionError("mock task exhausted without a decision")


def tick(store: EventStore, project_id: str, agent_id: str, policy: PolicyConfig) -> TickSummary:
    """Advance admitted demo tasks without external effects.

    The SQLite transaction is the recovery boundary. A killed process leaves
    neither a partial mock task nor an orphaned budget reservation.
    """
    if policy.mode != DEMO_MODE:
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

            demo_task = is_seeded_task(db, project_id, candidate["task_id"])
            allow_handoff = False
            if demo_task:
                planner = db.execute(
                    "SELECT provider FROM agents WHERE project_id = ? AND agent_id = ?",
                    (project_id, PLANNER),
                ).fetchone()
                allow_handoff = planner is not None and planner["provider"] == "mock"
                reviewer = db.execute(
                    """SELECT provider FROM agents WHERE project_id = ? AND agent_id = ?""",
                    (project_id, REVIEWER),
                ).fetchone()
                if agent_id != IMPLEMENTER or reviewer is None or reviewer["provider"] != "mock":
                    raise PolicyDenied("a seeded demo task requires separate mock implementer and reviewer")

            # Reserve the worst case before entering the atomic rework loop.
            provider_calls = 2 * (1 + policy.max_rework_attempts) if demo_task else 1
            try:
                reservation = control.reserve(tick_id, operation, provider_calls=provider_calls)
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
            if demo_task:
                base = read_fixture(policy, project_id, operation)
                state = _run_mock_task(
                    store, coordinator, project_id, lease, base,
                    deadline=deadline, lease_deadline=reservation.deadline,
                    rework_limit=policy.max_rework_attempts, key=key, tick_id=tick_id,
                    run_id=reservation.reservation_id, phases=phases, allow_handoff=allow_handoff,
                )
            else:
                # Preserve the P1-05 state-only path for existing unseeded tasks.
                for phase, target in _DEMO_STEPS:
                    if monotonic() >= deadline:
                        raise BudgetExceeded("tick deadline reached while processing a demo task")
                    coordinator.transition_task(
                        lease.task_id, target, agent_id=lease.agent_id,
                        fencing_token=lease.fencing_token, idempotency_key=f"{key}:{phase}",
                    )
                    phases.append(phase)
                state = LoopState.REFLECT
            control.release(reservation.reservation_id)
            processed += 1

        event = store.append(EventDraft(
            schema_version=1, event_id=str(uuid4()), timestamp=datetime.now(UTC),
            project_id=project_id, correlation_id=tick_id, type=EventType.RUN_CHECKPOINTED,
            source="tick", mode=policy.mode,
            payload={
                "state": state, "reason": reason, "processed": processed, "recovered": recovered,
                "simulation": True, "phases": phases,
            },
        ))
        snapshot = store.checkpoint(project_id)
        assert snapshot.sequence == event.sequence

    return TickSummary(tick_id, state, reason, processed, recovered, snapshot.sequence)
