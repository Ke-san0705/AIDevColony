import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from fastapi.testclient import TestClient

from backend.api import create_app

from backend.coordinator import Coordinator
from backend.event_store import EventStore
from backend.events import EventType
from backend.execution_control import BudgetExceeded, ExecutionControl, ExecutionStopped
from backend.policy import Operation, PolicyDenied, load_policy
from backend.state_machine import OrganizationState as O, TaskState as T

CALL = Operation("local/demo", "main", "provider_call")
WRITE = Operation("local/demo", "main", "write_file", ("fixtures/demo-repo/result.txt",))
PROJECT = "local-demo"
TTL = timedelta(seconds=30)


def reducer(state, event):
    return state


@pytest.fixture
def setup(tmp_path):
    db = tmp_path / "execution.db"
    store = EventStore(db, reducer)
    store.create_project(PROJECT, repo_ref=CALL.repository, goal="demo",
                         default_branch="main", state=O.RUNNING)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute(
            """INSERT INTO agents (project_id, agent_id, provider, model, status)
               VALUES (?, 'worker', 'mock', 'demo', 'idle')""",
            (PROJECT,),
        )
    return db, store


@pytest.mark.parametrize(
    ("limit", "reason", "new_tick", "release"),
    [
        ("max_concurrent_runs", "concurrent runs", True, False),
        ("max_tasks_per_tick", "tasks per tick", False, True),
        ("max_provider_calls_per_tick", "calls per tick", False, True),
        ("max_daily_provider_calls", "daily calls", True, True),
    ],
)
def test_each_limit_allows_exactly_limit_and_rejects_limit_plus_one(
    setup, limit, reason, new_tick, release,
):
    _, store = setup
    policy = load_policy().model_copy(update={
        "max_concurrent_runs": 5, "max_tasks_per_tick": 5,
        "max_provider_calls_per_tick": 5, "max_daily_provider_calls": 5, limit: 2,
    })
    control = ExecutionControl(store, PROJECT, policy)
    for _ in range(2):
        reservation = control.reserve("tick", CALL, provider_calls=1)
        assert reservation.cost == "unknown"
        if release:
            control.release(reservation.reservation_id)
    with pytest.raises(BudgetExceeded, match=reason):
        control.reserve("next" if new_tick else "tick", CALL, provider_calls=1)
    assert [event.payload for event in store.read(PROJECT) if event.type == EventType.BUDGET_UPDATED] == [
        {"provider_calls_reserved": 1, "cost": "unknown"},
    ] * 2


@pytest.mark.parametrize("limit", [
    "max_concurrent_runs", "max_tasks_per_tick",
    "max_provider_calls_per_tick", "max_daily_provider_calls",
])
def test_racing_reservations_share_counters(setup, limit):
    db, store = setup
    policy = load_policy().model_copy(update={
        "max_concurrent_runs": 4, "max_tasks_per_tick": 4,
        "max_provider_calls_per_tick": 4, "max_daily_provider_calls": 4, limit: 2,
    })
    barrier = Barrier(3)

    def reserve(_):
        control = ExecutionControl(store, PROJECT, policy)
        barrier.wait(timeout=10)
        try:
            return control.reserve("tick", CALL, provider_calls=1)
        except BudgetExceeded:
            return None

    with ThreadPoolExecutor(3) as pool:
        accepted = [result for result in pool.map(reserve, range(3)) if result is not None]
    assert len(accepted) == 2

    if limit != "max_concurrent_runs":
        return

    reopened = ExecutionControl(EventStore(db, reducer), PROJECT, policy)
    with pytest.raises(BudgetExceeded, match="concurrent"):
        reopened.reserve("next", CALL, provider_calls=1)
    reopened.release(accepted[0].reservation_id)
    reopened.release(accepted[0].reservation_id)
    assert reopened.reserve("tick", CALL, provider_calls=1)
    with pytest.raises(BudgetExceeded, match="concurrent"):
        reopened.reserve("next", CALL, provider_calls=1)


def test_tick_deadline_survives_reopen_and_daily_budget_uses_utc(setup):
    db, store = setup
    now = [datetime(2026, 1, 1, 23, 59, 59, tzinfo=UTC)]
    policy = load_policy().model_copy(update={"max_tick_seconds": 1, "max_daily_provider_calls": 1})
    reservation = ExecutionControl(store, PROJECT, policy, clock=lambda: now[0]).reserve(
        "tick", CALL, provider_calls=1,
    )
    assert reservation.deadline == now[0] + timedelta(seconds=1)
    now[0] = reservation.deadline
    reopened = ExecutionControl(EventStore(db, reducer), PROJECT, policy, clock=lambda: now[0])
    reopened.release(reservation.reservation_id)
    with pytest.raises(BudgetExceeded, match="deadline"):
        reopened.reserve("tick", CALL, provider_calls=1)
    assert reopened.reserve("new-day", CALL, provider_calls=1)


@pytest.mark.parametrize("operation", [
    replace(WRITE, repository="local/other"),
    replace(WRITE, branch="other"),
    replace(WRITE, tool="deploy"),
    replace(WRITE, paths=()),
    replace(WRITE, paths=("fixtures/demo-repo-other/result.txt",)),
    replace(WRITE, paths=("fixtures/demo-repo/../../backend/policy.toml",)),
    replace(WRITE, paths=("/fixtures/demo-repo/result.txt",)),
    replace(WRITE, paths=(r"fixtures/demo-repo\result.txt",)),
    replace(WRITE, paths=("fixtures/demo-repo/.git/config",)),
    replace(WRITE, paths=(WRITE.paths[0], "README.md")),
])
def test_denied_operations_do_not_consume_budget(setup, tmp_path, operation):
    _, store = setup
    policy = load_policy().model_copy(update={"max_tasks_per_tick": 1})
    control = ExecutionControl(store, PROJECT, policy, checkout=tmp_path)
    with pytest.raises(PolicyDenied):
        control.reserve("tick", operation)
    assert control.reserve("tick", WRITE)


@pytest.mark.parametrize("path", [
    "backend/policy.toml", "backend/event_store.py", "backend/schema.sql",
    "backend/execution_control.py", "backend/coordinator.py", "tests/test_policy.py",
    ".github/workflows/ci.yml", "docs/DESIGN.md",
])
def test_protected_paths_override_trusted_allowlist(setup, tmp_path, path):
    _, store = setup
    policy = load_policy().model_copy(update={"path_allowlist": (path,)})
    control = ExecutionControl(store, PROJECT, policy, checkout=tmp_path)
    with pytest.raises(PolicyDenied, match="protected"):
        control.reserve("tick", replace(WRITE, paths=(path,)))


def test_file_aliases_are_denied(setup, tmp_path):
    _, store = setup
    protected = tmp_path / "policy.toml"
    protected.touch()
    target = tmp_path / WRITE.paths[0]
    target.parent.mkdir(parents=True)
    control = ExecutionControl(store, PROJECT, load_policy(), checkout=tmp_path)
    target.symlink_to(protected)
    with pytest.raises(PolicyDenied, match="symbolic"):
        control.reserve("tick", WRITE)
    target.unlink()
    target.hardlink_to(protected)
    with pytest.raises(PolicyDenied, match="hard-linked"):
        control.reserve("tick", WRITE)


@pytest.mark.parametrize(("begin", "end"), [(O.PAUSING, O.PAUSED), (O.STOPPING, O.STOPPED)])
@pytest.mark.parametrize("via_api", [False, True])
def test_stop_blocks_starts_and_only_explicit_resume_reopens_admission(setup, begin, end, via_api):
    db, store = setup
    coordinator = Coordinator(store, PROJECT)
    for task in ("first", "second"):
        coordinator.propose_task(task, dedupe_key=task)
        coordinator.transition_task(task, T.READY, idempotency_key=f"ready:{task}")
    lease = coordinator.claim_next("worker", ttl=TTL, idempotency_key="claim")
    if via_api:
        command = "pause" if begin == O.PAUSING else "stop"
        with TestClient(create_app(db), base_url="http://127.0.0.1",
                        client=("127.0.0.1", 50000)) as client:
            response = client.post(f"/api/projects/{PROJECT}/commands",
                                   json={"command": command, "idempotency_key": "begin"})
            assert response.status_code == 200
            assert response.json()["payload"]["to"] == end
    else:
        coordinator.transition_organization(begin, idempotency_key="begin")
    with pytest.raises(ExecutionStopped):
        ExecutionControl(store, PROJECT, load_policy()).reserve("tick", CALL, provider_calls=1)
    with pytest.raises(ExecutionStopped):
        coordinator.transition_task(
            lease.task_id, T.RUNNING, agent_id=lease.agent_id,
            fencing_token=lease.fencing_token, idempotency_key="start",
        )
    if not via_api:
        coordinator.transition_organization(end, idempotency_key="end")

    subprocess.run(
        [sys.executable, "-c", """
import sys
from datetime import timedelta
from pathlib import Path
from backend.coordinator import Coordinator
from backend.event_store import EventStore
from backend.execution_control import ExecutionControl, ExecutionStopped
from backend.policy import Operation, load_policy

store = EventStore(Path(sys.argv[1]), lambda state, event: state)
project = "local-demo"
assert Coordinator(store, project).claim_next(
    "worker", ttl=timedelta(seconds=30), idempotency_key="restart-poll",
) is None
try:
    ExecutionControl(store, project, load_policy()).reserve(
        "tick", Operation("local/demo", "main", "provider_call"), provider_calls=1,
    )
except ExecutionStopped:
    pass
else:
    raise AssertionError("reservation accepted while stopped")
""", str(db)],
        check=True,
    )

    reopened = Coordinator(EventStore(db, reducer), PROJECT)
    reopened.transition_organization(O.RUNNING, idempotency_key="explicit-resume")
    assert reopened.claim_next("worker", ttl=TTL, idempotency_key="resumed").task_id == "second"
    assert ExecutionControl(store, PROJECT, load_policy()).reserve("tick", CALL, provider_calls=1)
