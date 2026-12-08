import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier

import pytest
from pydantic import ValidationError

from backend.event_store import EventStore, Snapshot, State
from backend.events import Event, EventDraft, EventType


def task_state(state: State, event: Event) -> State:
    if event.task_id is not None and "state" in event.payload:
        state[event.task_id] = event.payload["state"]
    return state


def register(store: EventStore, project_id: str) -> None:
    store.create_project(
        project_id, repo_ref="fixtures/demo-repo", goal="Demo",
        default_branch="main", state="RUNNING",
    )


def draft(event_id: str, project_id: str = "demo", **overrides: object) -> EventDraft:
    return EventDraft.model_validate({
        "schema_version": 1,
        "event_id": event_id,
        "timestamp": "2026-12-08T04:30:00Z",
        "type": EventType.TASK_PROPOSED,
        "project_id": project_id,
        "task_id": "task-1",
        "correlation_id": "corr-1",
        "source": "test",
        "mode": "demo",
        "payload": {"state": "PROPOSED"},
        **overrides,
    })


def test_rebuild_matches_checkpoint_after_reopen_and_replays_only_tail(tmp_path):
    path = tmp_path / "colony.db"
    store = EventStore(path, task_state)
    register(store, "demo")
    register(store, "other")
    assert store.checkpoint("demo") == Snapshot("demo", 0, {})

    first = store.append(draft("evt-1"))
    second = store.append(draft("evt-2", task_id="task-2"))
    other = store.append(draft("evt-other", "other", payload={"state": "READY"}))
    assert (first.sequence, second.sequence, other.sequence) == (1, 2, 1)
    assert store.read("demo") == [first, second]
    assert store.read("demo", after=1) == [second]
    assert store.read("demo", after=2) == []
    assert store.read("other") == [other]

    snapshot = store.checkpoint("demo")
    assert snapshot == Snapshot("demo", 2, {"task-1": "PROPOSED", "task-2": "PROPOSED"})
    third = store.append(draft(
        "evt-3", type=EventType.TASK_STATE_CHANGED, payload={"state": "READY"},
        agent_id="agent-1", run_id="run-1",
    ))

    applied = []

    def track_replay(state: State, event: Event) -> State:
        applied.append(event)
        return task_state(state, event)

    reopened = EventStore(path, track_replay)
    rebuilt = reopened.rebuild("demo")
    assert applied == [third]
    assert rebuilt == Snapshot("demo", 3, {"task-1": "READY", "task-2": "PROPOSED"})
    assert reopened.rebuild("demo", from_checkpoint=False) == rebuilt
    assert reopened.checkpoint("demo") == rebuilt
    assert reopened.checkpoint("demo") == rebuilt
    assert reopened.rebuild("other") == Snapshot("other", 1, {"task-1": "READY"})
    assert reopened.read("demo", after=snapshot.sequence) == [third]

    # Once the latest checkpoint is saved, reopening can restore it with zero replay.
    applied.clear()
    final = EventStore(path, track_replay)
    assert final.rebuild("demo") == rebuilt
    assert applied == []


def test_schema_uses_wal_and_events_are_append_only(tmp_path):
    path = tmp_path / "colony.db"
    store = EventStore(path, task_state)
    register(store, "demo")
    event = store.append(draft("evt-1"))

    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)
        tables = {row[0] for row in db.execute(
            "SELECT name FROM sqlite_schema WHERE type = 'table'"
        )}
        assert {
            "projects", "agents", "tasks", "discussions", "runs", "artifacts",
            "memories", "policies", "events", "checkpoints",
        } <= tables
        for sql in (
            "UPDATE events SET source = 'other'",
            "DELETE FROM events",
            "INSERT OR REPLACE INTO events SELECT * FROM events",
        ):
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                db.execute(sql)

    assert store.read("demo") == [event]


def test_rejected_append_leaves_no_sequence_gap(tmp_path):
    store = EventStore(tmp_path / "colony.db", task_state)
    register(store, "demo")
    store.append(draft("evt-1"))
    with pytest.raises(sqlite3.IntegrityError):
        store.append(draft("evt-1"))
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        store.append(draft("evt-unregistered", "missing"))

    unsafe = draft("evt-invalid")
    unsafe.payload["raw_log"] = "fixture"
    with pytest.raises(ValidationError, match="prohibited key"):
        store.append(unsafe)

    assert store.append(draft("evt-2")).sequence == 2


@pytest.mark.parametrize("after", [-1, True, "1", 2**63])
def test_invalid_cursor(tmp_path, after):
    store = EventStore(tmp_path / "colony.db", task_state)
    with pytest.raises(ValueError, match="after"):
        store.read("demo", after=after)


def test_concurrent_connections_assign_contiguous_sequences_per_project(tmp_path):
    path = tmp_path / "colony.db"
    store = EventStore(path, task_state)
    projects = ("demo", "other")
    for project in projects:
        register(store, project)

    workers = 8
    writes = 12
    start = Barrier(workers, timeout=10)
    writers = [EventStore(path, task_state) for _ in range(workers)]

    def append_batch(worker: int) -> list[Event]:
        start.wait()
        return [
            writers[worker].append(draft(f"evt-{project}-{worker}-{index}", project))
            for index in range(writes)
            for project in projects
        ]

    with ThreadPoolExecutor(max_workers=workers) as pool:
        appended = [event for batch in pool.map(append_batch, range(workers)) for event in batch]

    for project in projects:
        events = store.read(project)
        assert [event.sequence for event in events] == list(range(1, workers * writes + 1))
        assert {event.event_id: event.sequence for event in events} == {
            event.event_id: event.sequence for event in appended if event.project_id == project
        }
