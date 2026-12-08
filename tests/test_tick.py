import json
import subprocess
import sys
from datetime import timedelta

import pytest

from backend.coordinator import Coordinator
from backend.event_store import EventStore
from backend.events import EventType
from backend.policy import load_policy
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


def cli(path):
    return subprocess.run(
        [sys.executable, "-m", "backend", "tick", "--db", str(path),
         "--project", PROJECT, "--agent", AGENT],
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
