from itertools import product

import pytest

from backend.state_machine import (
    ORGANIZATION_TRANSITIONS,
    TASK_TRANSITIONS,
    InvalidTransition,
    OrganizationState,
    TaskState,
    require_organization_transition,
    require_task_transition,
)

TASK_EDGES = {
    "PROPOSED": "READY BLOCKED CANCELLED",
    "READY": "CLAIMED BLOCKED CANCELLED",
    "CLAIMED": "RUNNING READY RETRY_WAIT BLOCKED FAILED CANCELLED",
    "RUNNING": "VERIFYING RETRY_WAIT BLOCKED FAILED CANCELLED",
    "VERIFYING": "REVIEWING RETRY_WAIT BLOCKED FAILED CANCELLED",
    "REVIEWING": "INTEGRATING RETRY_WAIT BLOCKED FAILED CANCELLED",
    "INTEGRATING": "SUCCEEDED RETRY_WAIT BLOCKED FAILED CANCELLED",
    "RETRY_WAIT": "READY BLOCKED FAILED CANCELLED",
    "BLOCKED": "READY FAILED CANCELLED",
    "SUCCEEDED": "",
    "FAILED": "",
    "CANCELLED": "",
}
ORGANIZATION_EDGES = {
    "RUNNING": "IDLE PAUSING STOPPING BUDGET_EXHAUSTED DEGRADED",
    "IDLE": "RUNNING PAUSING STOPPING BUDGET_EXHAUSTED DEGRADED",
    "PAUSING": "PAUSED STOPPING DEGRADED",
    "PAUSED": "RUNNING STOPPING",
    "STOPPING": "STOPPED DEGRADED",
    "STOPPED": "RUNNING",
    "BUDGET_EXHAUSTED": "RUNNING PAUSING STOPPING DEGRADED",
    "DEGRADED": "RUNNING PAUSING STOPPING STOPPED",
}


def test_state_sets_match_design():
    assert set(TaskState) == set(TASK_EDGES) == set(TASK_TRANSITIONS)
    assert set(OrganizationState) == set(ORGANIZATION_EDGES) == set(ORGANIZATION_TRANSITIONS)


@pytest.mark.parametrize("current,target", product(TaskState, repeat=2))
def test_task_transition_matrix(current, target):
    if target in TASK_EDGES[current].split():
        require_task_transition(current, target)
    else:
        with pytest.raises(InvalidTransition):
            require_task_transition(current, target)


@pytest.mark.parametrize("current,target", product(OrganizationState, repeat=2))
def test_organization_transition_matrix(current, target):
    if target in ORGANIZATION_EDGES[current].split():
        require_organization_transition(current, target)
    else:
        with pytest.raises(InvalidTransition):
            require_organization_transition(current, target)
