from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta
import sqlite3
from threading import Barrier

import pytest

from backend.coordinator import Coordinator, IdempotencyConflict, StaleLease
from backend.event_store import EventStore
from backend.events import EventType
from backend.state_machine import InvalidTransition, OrganizationState as O, TaskState as T

TTL = timedelta(seconds=30)


def reduce_tasks(state, event):
    if event.task_id is None:
        return state
    return {**state, event.task_id: event.payload.get("to", event.payload.get("state"))}


@pytest.fixture
def setup(tmp_path):
    path = tmp_path / "coordinator.db"
    store = EventStore(path, reduce_tasks)
    now = [datetime(2026, 1, 1, tzinfo=UTC)]
    for project in ("demo", "other"):
        store.create_project(project, repo_ref="local/demo", goal="demo",
                             default_branch="main", state=O.RUNNING)
    with closing(sqlite3.connect(path)) as db, db:
        db.executemany(
            """INSERT INTO agents (project_id, agent_id, provider, model, status)
               VALUES (?, ?, 'mock', 'demo', 'idle')""",
            [("demo", "worker-a"), ("demo", "worker-b"), ("other", "worker-a")],
        )
    return path, store, Coordinator(store, "demo", clock=lambda: now[0]), now


def ready(coordinator, task, **proposal):
    coordinator.propose_task(task, dedupe_key=task, **proposal)
    coordinator.transition_task(task, T.READY, idempotency_key=f"ready:{task}")


def advance(coordinator, lease, target, key):
    return coordinator.transition_task(
        lease.task_id, target, idempotency_key=key,
        agent_id=lease.agent_id, fencing_token=lease.fencing_token,
    )


def test_dependency_selection_replay_and_event_rebuild(setup):
    path, store, coordinator, now = setup
    ready(coordinator, "first", dependencies=("parent",))
    ready(coordinator, "missing", dependencies=("unknown",))
    ready(coordinator, "parent")
    lease = coordinator.claim_next("worker-a", ttl=TTL, idempotency_key="claim-parent")
    assert lease.task_id == "parent"

    advance(coordinator, lease, T.RUNNING, "start")
    reopened = Coordinator(EventStore(path, reduce_tasks), "demo", clock=lambda: now[0])
    assert reopened.claim_next("worker-a", ttl=TTL, idempotency_key="claim-parent") == lease
    with pytest.raises(IdempotencyConflict):
        reopened.claim_next("worker-b", ttl=TTL, idempotency_key="claim-parent")
    for step in (T.VERIFYING, T.REVIEWING, T.INTEGRATING, T.SUCCEEDED):
        advance(reopened, lease, step, step.value)
    assert advance(reopened, lease, T.RUNNING, "start") == T.RUNNING
    assert reopened.claim_next("worker-b", ttl=TTL, idempotency_key="claim-child").task_id == "first"
    assert reopened.claim_next("worker-b", ttl=TTL, idempotency_key="empty") is None

    events = store.read("demo")
    assert [event.task_id for event in events if event.type == EventType.TASK_CLAIMED] == [
        "parent", "first",
    ]
    assert sum(event.payload.get("to") == T.RUNNING for event in events) == 1
    assert store.checkpoint("demo") == store.rebuild("demo", from_checkpoint=False)
    assert store.rebuild("demo").state == {"first": T.CLAIMED, "parent": T.SUCCEEDED, "missing": T.READY}
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT SUM(attempts) FROM tasks").fetchone()[0] == 2


@pytest.mark.parametrize("started", [False, True])
def test_expiry_at_deadline_and_fencing_after_reopen(setup, started):
    path, store, coordinator, now = setup
    ready(coordinator, "task")
    old = coordinator.claim_next("worker-a", ttl=TTL, idempotency_key="claim-old")
    if started:
        advance(coordinator, old, T.RUNNING, "start-old")
    assert coordinator.recover_expired() == []
    now[0] += TTL
    reopened = Coordinator(EventStore(path, reduce_tasks), "demo", clock=lambda: now[0])
    target = T.VERIFYING if started else T.RUNNING
    with pytest.raises(StaleLease):
        advance(reopened, old, target, "expired-write")
    assert reopened.recover_expired() == ["task"]
    assert reopened.recover_expired() == []
    with pytest.raises(StaleLease):
        advance(reopened, old, target, "released-write")
    if started:
        assert store.rebuild("demo").state["task"] == T.RETRY_WAIT
        assert reopened.claim_next("worker-a", ttl=TTL, idempotency_key="wait") is None
        reopened.transition_task("task", T.READY, idempotency_key="retry")
    assert reopened.claim_next("worker-a", ttl=TTL, idempotency_key="claim-old") == old
    new = reopened.claim_next("worker-a", ttl=TTL, idempotency_key="claim-new")
    assert new.fencing_token > old.fencing_token
    with pytest.raises(StaleLease):
        advance(reopened, old, T.RUNNING, "stale-write")
    with pytest.raises(StaleLease):
        reopened.transition_task("task", T.RUNNING, idempotency_key="wrong-agent",
                                 agent_id="worker-b", fencing_token=new.fencing_token)
    assert advance(reopened, new, T.RUNNING, "start-new") == T.RUNNING
    assert sum(event.payload.get("reason") == "lease_expired" for event in store.read("demo")) == 1


def test_invalid_transitions_and_no_claim_while_paused(setup):
    _, store, coordinator, _ = setup
    ready(coordinator, "task")
    with pytest.raises(InvalidTransition):
        coordinator.transition_task("task", T.CLAIMED, idempotency_key="direct")
    with pytest.raises(InvalidTransition):
        coordinator.transition_task("task", T.SUCCEEDED, idempotency_key="skip")
    with pytest.raises(InvalidTransition):
        coordinator.transition_organization(O.PAUSED, idempotency_key="pause")
    coordinator.transition_organization(O.PAUSING, idempotency_key="pausing")
    coordinator.transition_organization(O.PAUSED, idempotency_key="pause")
    assert coordinator.claim_next("worker-a", ttl=TTL, idempotency_key="paused-poll") is None
    coordinator.transition_organization(O.RUNNING, idempotency_key="resume")
    assert coordinator.transition_organization(O.PAUSED, idempotency_key="pause") == O.PAUSED
    assert coordinator.claim_next("worker-a", ttl=TTL, idempotency_key="paused-poll") is None
    lease = coordinator.claim_next("worker-a", ttl=TTL, idempotency_key="running-poll")
    with pytest.raises(StaleLease):
        coordinator.transition_task("task", T.RUNNING, idempotency_key="missing-fence")
    assert advance(coordinator, lease, T.RUNNING, "start") == T.RUNNING
    assert sum(event.type == EventType.SYSTEM_PAUSED for event in store.read("demo")) == 1


def test_dedupe_and_claim_are_atomic_across_connections(setup):
    _, store, coordinator, _ = setup
    barrier = Barrier(2)

    def propose(task_id):
        barrier.wait()
        return coordinator.propose_task(task_id, dedupe_key="same-issue")

    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(propose, ("task-a", "task-b"))
    assert first == second
    assert Coordinator(store, "other").propose_task("task-c", dedupe_key="same-issue") == "task-c"
    coordinator.transition_task(first, T.READY, idempotency_key="ready")

    def claim(agent):
        barrier.wait()
        return coordinator.claim_next(agent, ttl=TTL, idempotency_key=agent)

    with ThreadPoolExecutor(2) as pool:
        leases = list(pool.map(claim, ("worker-a", "worker-b")))
    assert sum(lease is not None for lease in leases) == 1
    assert [event.type for event in store.read("demo")] == [
        EventType.TASK_PROPOSED, EventType.TASK_STATE_CHANGED, EventType.TASK_CLAIMED,
    ]


def test_command_and_idempotency_record_roll_back_on_event_failure(setup):
    path, store, coordinator, _ = setup
    ready(coordinator, "task")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            """CREATE TRIGGER fail_claim BEFORE INSERT ON events
               WHEN NEW.type = 'task.claimed'
               BEGIN SELECT RAISE(ABORT, 'test write failure'); END"""
        )
    with pytest.raises(sqlite3.IntegrityError, match="test write failure"):
        coordinator.claim_next("worker-a", ttl=TTL, idempotency_key="claim")
    assert store.rebuild("demo").state["task"] == T.READY
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DROP TRIGGER fail_claim")
    lease = coordinator.claim_next("worker-a", ttl=TTL, idempotency_key="claim")
    assert lease.fencing_token == 1
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT attempts FROM tasks").fetchone()[0] == 1


def test_concurrent_redelivery_of_same_claim_returns_one_lease(setup):
    path, store, coordinator, _ = setup
    ready(coordinator, "task")
    ready(coordinator, "task-2")
    barrier = Barrier(2)

    def deliver(_):
        barrier.wait()
        return coordinator.claim_next("worker-a", ttl=TTL, idempotency_key="shared")

    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(deliver, range(2))
    assert first == second
    assert first.task_id == "task"
    assert sum(event.type == EventType.TASK_CLAIMED for event in store.read("demo")) == 1
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT SUM(attempts) FROM tasks").fetchone()[0] == 1


def test_reopen_issue_2_database_preserves_ready_task(setup):
    path, _, _, now = setup
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DROP TABLE coordinator_operations")
        db.execute("DROP TABLE task_deduplication")
        db.execute("DROP TABLE task_fences")
        db.execute(
            "INSERT INTO tasks (project_id, task_id, state) VALUES ('demo', 'existing', 'READY')"
        )
    store = EventStore(path, reduce_tasks)
    coordinator = Coordinator(store, "demo", clock=lambda: now[0])
    lease = coordinator.claim_next("worker-a", ttl=TTL, idempotency_key="claim-existing")
    assert lease.task_id == "existing"
    assert lease.fencing_token == 1
