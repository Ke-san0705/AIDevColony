"""Task and organization lifecycles from DESIGN.md §6."""

from enum import StrEnum


class TaskState(StrEnum):
    PROPOSED = "PROPOSED"
    READY = "READY"
    CLAIMED = "CLAIMED"
    RUNNING = "RUNNING"
    VERIFYING = "VERIFYING"
    REVIEWING = "REVIEWING"
    INTEGRATING = "INTEGRATING"
    SUCCEEDED = "SUCCEEDED"
    RETRY_WAIT = "RETRY_WAIT"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class OrganizationState(StrEnum):
    RUNNING = "RUNNING"
    IDLE = "IDLE"
    PAUSING = "PAUSING"
    PAUSED = "PAUSED"
    STOPPING = "STOPPING"
    STOPPED = "STOPPED"
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
    DEGRADED = "DEGRADED"


T = TaskState
O = OrganizationState

# READY from CLAIMED is reserved for expiry recovery. Other interrupted
# attempts enter RETRY_WAIT and can be made READY by the scheduler.
_INTERRUPTED = frozenset({T.RETRY_WAIT, T.BLOCKED, T.FAILED, T.CANCELLED})
TASK_TRANSITIONS = {
    T.PROPOSED: frozenset({T.READY, T.BLOCKED, T.CANCELLED}),
    T.READY: frozenset({T.CLAIMED, T.BLOCKED, T.CANCELLED}),
    T.CLAIMED: _INTERRUPTED | {T.RUNNING, T.READY},
    T.RUNNING: _INTERRUPTED | {T.VERIFYING},
    T.VERIFYING: _INTERRUPTED | {T.REVIEWING},
    T.REVIEWING: _INTERRUPTED | {T.INTEGRATING},
    T.INTEGRATING: _INTERRUPTED | {T.SUCCEEDED},
    T.RETRY_WAIT: frozenset({T.READY, T.BLOCKED, T.FAILED, T.CANCELLED}),
    T.BLOCKED: frozenset({T.READY, T.FAILED, T.CANCELLED}),
    T.SUCCEEDED: frozenset(),
    T.FAILED: frozenset(),
    T.CANCELLED: frozenset(),
}

ORGANIZATION_TRANSITIONS = {
    O.RUNNING: frozenset({O.IDLE, O.PAUSING, O.STOPPING, O.BUDGET_EXHAUSTED, O.DEGRADED}),
    O.IDLE: frozenset({O.RUNNING, O.PAUSING, O.STOPPING, O.BUDGET_EXHAUSTED, O.DEGRADED}),
    O.PAUSING: frozenset({O.PAUSED, O.STOPPING, O.DEGRADED}),
    O.PAUSED: frozenset({O.RUNNING, O.STOPPING}),
    O.STOPPING: frozenset({O.STOPPED, O.DEGRADED}),
    O.STOPPED: frozenset({O.RUNNING}),
    O.BUDGET_EXHAUSTED: frozenset({O.RUNNING, O.PAUSING, O.STOPPING, O.DEGRADED}),
    O.DEGRADED: frozenset({O.RUNNING, O.PAUSING, O.STOPPING, O.STOPPED}),
}

LEASED_TASK_STATES = frozenset({T.CLAIMED, T.RUNNING, T.VERIFYING, T.REVIEWING, T.INTEGRATING})


class InvalidTransition(ValueError):
    pass


def require_task_transition(current: TaskState, target: TaskState) -> None:
    if target not in TASK_TRANSITIONS[current]:
        raise InvalidTransition(f"invalid task transition {current} -> {target}")


def require_organization_transition(current: OrganizationState, target: OrganizationState) -> None:
    if target not in ORGANIZATION_TRANSITIONS[current]:
        raise InvalidTransition(f"invalid organization transition {current} -> {target}")
