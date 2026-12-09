import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import timedelta

import pytest

from backend.coordinator import Coordinator
from backend.event_store import EventStore
from backend.events import EventType
from backend.policy import load_policy
from backend.state_sync import STATE_DB, STATE_REF, StateConflict, synced_database
from backend.state_machine import OrganizationState, TaskState
from backend.tick import LoopState, reduce_tick, tick

PROJECT = "local-demo"
AGENT = "worker"


@pytest.fixture
def setup(tmp_path):
    path = tmp_path / "tick.db"
    store = EventStore(path, reduce_tick)
    store.create_project(
        PROJECT, repo_ref="local/demo", default_branch="main", goal="demo",
        state=OrganizationState.RUNNING,
    )
    with store._transaction(write=True) as db:
        db.execute(
            "INSERT INTO agents (project_id, agent_id, provider, model, status) "
            "VALUES (?, ?, 'mock', 'demo', 'idle')",
            (PROJECT, AGENT),
        )
    return path, store, Coordinator(store, PROJECT)


def cli(path=None, *, remote=None):
    args = [sys.executable, "-m", "backend", "tick", "--project", PROJECT, "--agent", AGENT]
    if path is not None:
        args.extend(["--db", str(path)])
    if remote is not None:
        args.extend(["--state-remote", str(remote)])
    return subprocess.run(
        args,
        capture_output=True, text=True, timeout=10,
    )


def test_bounded_ticks_and_idle_checkpoint(setup):
    path, store, coordinator = setup
    coordinator.propose_task("child", dedupe_key="child", dependencies=("parent",))
    coordinator.propose_task("parent", dedupe_key="parent")
    coordinator.propose_task("blocked", dedupe_key="blocked", dependencies=("missing",))
    policy = load_policy().model_copy(update={"max_tasks_per_tick": 1})

    for _ in range(2):
        result = tick(store, PROJECT, AGENT, policy)
        assert (result.processed, result.state, result.reason) == (1, LoopState.REFLECT, "task_limit")

    idle_cli = cli(path)
    assert idle_cli.returncode == 0, idle_cli.stderr
    idle = json.loads(idle_cli.stdout)
    assert (idle["processed"], idle["state"], idle["reason"]) == (0, "WAITING", "no_candidate")
    events = store.read(PROJECT)
    assert [event.task_id for event in events if event.type == EventType.TASK_CLAIMED] == [
        "parent", "child",
    ]
    with store._transaction() as db:
        assert db.execute("SELECT state, attempts FROM tasks WHERE task_id = 'blocked'").fetchone()[:] == (
            TaskState.PROPOSED, 0,
        )
        assert db.execute("SELECT COUNT(*) FROM execution_reservations").fetchone()[0] == 2
        assert db.execute("SELECT COUNT(*) FROM checkpoints").fetchone()[0] == 3
    snapshot = EventStore(path, reduce_tick).rebuild(PROJECT)
    assert snapshot.sequence == idle["checkpoint_sequence"]
    assert snapshot.state["tick"]["state"] == "WAITING"


def test_hard_exit_mid_tick_rolls_back_and_restart_recovers(setup):
    path, store, coordinator = setup
    coordinator.propose_task("task", dedupe_key="task")
    coordinator.transition_task("task", TaskState.READY, idempotency_key="ready")
    coordinator.claim_next(AGENT, ttl=timedelta(microseconds=1), idempotency_key="old")

    interrupted = subprocess.run(
        [sys.executable, "-c", """
import os
import sys
from pathlib import Path
from backend.coordinator import Coordinator
from backend.event_store import EventStore
from backend.policy import load_policy
from backend.state_sync import STATE_DB, STATE_REF, StateConflict, synced_database
from backend.state_machine import TaskState
from backend.tick import reduce_tick, tick

transition_task = Coordinator.transition_task

def exit_at_running(self, task_id, target, **kwargs):
    result = transition_task(self, task_id, target, **kwargs)
    if result == TaskState.RUNNING:
        os._exit(73)
    return result

Coordinator.transition_task = exit_at_running
tick(EventStore(Path(sys.argv[1]), reduce_tick), 'local-demo', 'worker', load_policy())
""", str(path)],
        capture_output=True, text=True, timeout=10,
    )
    assert interrupted.returncode == 73, interrupted.stderr

    with store._transaction() as db:
        assert db.execute("SELECT state, attempts FROM tasks").fetchone()[:] == (TaskState.CLAIMED, 1)
        assert db.execute("SELECT COUNT(*) FROM execution_reservations").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM checkpoints").fetchone()[0] == 0

    recovered = cli(path)
    assert recovered.returncode == 0, recovered.stderr
    summary = json.loads(recovered.stdout)
    assert (summary["processed"], summary["recovered"]) == (1, 1)
    with store._transaction() as db:
        assert db.execute("SELECT state, attempts, lease FROM tasks").fetchone()[:] == (
            TaskState.SUCCEEDED, 2, None,
        )
        assert db.execute("SELECT active FROM execution_reservations").fetchone()[0] == 0
    assert sum(event.payload.get("to") == TaskState.RUNNING for event in store.read(PROJECT)) == 1


def test_tick_obeys_admission_and_stop(setup):
    _, store, coordinator = setup
    coordinator.propose_task("task", dedupe_key="task")
    policy = load_policy().model_copy(update={"max_provider_calls_per_tick": 0})
    assert tick(store, PROJECT, AGENT, policy).reason == "budget_limit"
    coordinator.transition_organization(OrganizationState.STOPPING, idempotency_key="stop")
    assert tick(store, PROJECT, AGENT, load_policy()).reason == "project_inactive"
    assert not any(event.type == EventType.TASK_CLAIMED for event in store.read(PROJECT))


def test_cli_reports_missing_database(tmp_path):
    path = tmp_path / "missing.db"
    result = cli(path)
    assert result.returncode == 1
    assert json.loads(result.stdout) == {"mode": "demo", "error": "FileNotFoundError"}
    assert not path.exists()


def git(repository, *args):
    return subprocess.check_output(["git", "-C", str(repository), *args], timeout=10)


@pytest.fixture
def state_remote(tmp_path, monkeypatch):
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "ADC Test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "adc@example.invalid")
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "--bare", str(remote))
    return remote


def test_separate_cli_ticks_persist_state(setup, state_remote, tmp_path):
    seed, _, coordinator = setup
    # Keep the WAL open so the seed's main file alone lacks the task.
    with closing(sqlite3.connect(seed)) as connection:
        connection.execute("SELECT COUNT(*) FROM tasks").fetchone()
        coordinator.propose_task("task", dedupe_key="task")
        assert seed.with_name(f"{seed.name}-wal").stat().st_size > 0
        first = cli(seed, remote=state_remote)
    assert first.returncode == 0, first.stdout
    first_summary = json.loads(first.stdout)
    assert first_summary["processed"] == 1

    seed.unlink()
    second = cli(remote=state_remote)
    assert second.returncode == 0, second.stdout
    second_summary = json.loads(second.stdout)
    assert second_summary["processed"] == 0
    first_sequence = first_summary["checkpoint_sequence"]
    second_sequence = second_summary["checkpoint_sequence"]
    assert second_sequence > first_sequence

    snapshot_path = tmp_path / "published.db"
    snapshot_path.write_bytes(git(state_remote, "show", f"{STATE_REF}:{STATE_DB}"))
    published = EventStore(snapshot_path, reduce_tick, read_only=True)
    events = published.read(PROJECT)
    assert [event.sequence for event in events] == list(range(1, second_sequence + 1))
    assert all(event.schema_version == 1 for event in events)
    with published._transaction() as db:
        assert db.execute("SELECT state, attempts FROM tasks").fetchone()[:] == (TaskState.SUCCEEDED, 1)
        assert [row[0] for row in db.execute("SELECT sequence FROM checkpoints ORDER BY sequence")] == [
            first_sequence, second_sequence,
        ]
    assert published.rebuild(PROJECT) == published.rebuild(PROJECT, from_checkpoint=False)
    assert git(state_remote, "rev-list", "--count", STATE_REF).strip() == b"2"


def test_unchanged_snapshot_skips_commit(setup, state_remote):
    seed, _, _ = setup
    with synced_database(str(state_remote), seed):
        pass
    tip = git(state_remote, "rev-parse", STATE_REF)
    with synced_database(str(state_remote), None) as path:
        EventStore(path, reduce_tick)
    assert git(state_remote, "rev-parse", STATE_REF) == tip


def test_push_conflict_preserves_latest_and_next_tick_reconciles(setup, state_remote):
    seed, _, coordinator = setup
    coordinator.propose_task("winner", dedupe_key="winner")
    with synced_database(str(state_remote), seed):
        pass

    with pytest.raises(StateConflict):
        with synced_database(str(state_remote), None) as path:
            stale = EventStore(path, reduce_tick)
            Coordinator(stale, PROJECT).propose_task("unpublished", dedupe_key="unpublished")
            winner = cli(remote=state_remote)
            assert winner.returncode == 0, winner.stdout
            assert json.loads(winner.stdout)["processed"] == 1
            winner_tip = git(state_remote, "rev-parse", STATE_REF)

    assert git(state_remote, "rev-parse", STATE_REF) == winner_tip
    next_tick = cli(remote=state_remote)
    assert next_tick.returncode == 0, next_tick.stdout
    assert json.loads(next_tick.stdout)["processed"] == 0
    assert git(state_remote, "rev-parse", f"{STATE_REF}^") == winner_tip
    with synced_database(str(state_remote), None) as path:
        store = EventStore(path, reduce_tick, read_only=True)
        with store._transaction() as db:
            assert [tuple(row) for row in db.execute("SELECT task_id, state FROM tasks")] == [
                ("winner", TaskState.SUCCEEDED),
            ]
