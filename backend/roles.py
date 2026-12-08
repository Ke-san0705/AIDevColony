"""Audit trail for a task-scoped implementation handoff."""

from datetime import UTC, datetime
from uuid import uuid4

from backend.event_store import EventStore
from backend.events import Event, EventDraft, EventType, JsonValue


def record_handoff(
    store: EventStore, evidence: tuple[Event, ...], *,
    previous: str, successor: str, nominator: str,
) -> None:
    """Record one discussion round and its outcome after the runner admits a successor."""
    result = evidence[-1]
    context = {
        "schema_version": 1, "project_id": result.project_id, "mode": result.mode,
        "source": "role_assignment", "task_id": result.task_id,
        "run_id": result.run_id, "correlation_id": result.correlation_id,
    }
    assignment = {"role": "implement", "from_agent_id": previous, "to_agent_id": successor}
    reason = ("verification_failed" if result.type == EventType.VERIFICATION_COMPLETED
              else "changes_requested")
    basis: dict[str, JsonValue] = {
        "reason": reason, "evidence_refs": [event.event_id for event in evidence],
    }
    with store._atomic_write():
        for kind, actor, payload in (
            (EventType.DISCUSSION_STARTED, None, {"topic": "implementation_rework", **basis}),
            (EventType.MESSAGE_RECORDED, nominator, {
                "intent": "VOLUNTEER" if nominator == successor else "PROPOSE_ROLE",
                **assignment, **basis,
            }),
            (EventType.DECISION_MADE, None, {"decision": "handoff", **assignment, **basis}),
            (EventType.AGENT_ROLE_CHANGED, successor, {**assignment, **basis}),
        ):
            store.append(EventDraft(
                **context, event_id=str(uuid4()), timestamp=datetime.now(UTC),
                type=kind, agent_id=actor, payload=payload,
            ))
