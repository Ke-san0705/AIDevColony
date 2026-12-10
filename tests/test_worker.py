"""Exercise the CLI, child processes and independent SQLite connections together."""

import json
import os
import sqlite3
import subprocess
import sys
from contextlib import contextmanager
from time import monotonic, sleep

from backend.coordinator import Coordinator
from backend.demo import PROJECT, seed_demo
from backend.event_store import EventStore
from backend.events import EventType
from backend.mock_adapter import BUG_TASK, COVERAGE_TASK
from backend.policy import DEFAULT_POLICY_PATH, load_policy
from backend.tick import reduce_tick
from backend.worker import DEMO_DELAY_ENV


def wait_for(predicate):
    deadline = monotonic() + 10
    while monotonic() < deadline:
        if result := predicate():
            return result
        sleep(0.02)
    raise AssertionError("worker did not reach the expected state")


def task_state(store, task_id):
    with store._transaction() as db:
        return db.execute(
            "SELECT state FROM tasks WHERE project_id = ? AND task_id = ?", (PROJECT, task_id),
        ).fetchone()[0]


def seeded_store(tmp_path, *scenarios):
    store = EventStore(tmp_path / "demo.sqlite3", reduce_tick)
    policy = load_policy(DEFAULT_POLICY_PATH)
    for scenario in scenarios:
        seed_demo(store, policy, scenario)
    return store


def worker_command(path, policy_path=DEFAULT_POLICY_PATH):
    return [sys.executable, "-m", "backend", "worker", "--db", str(path), "--policy", str(policy_path)]


@contextmanager
def running_worker(command, delay):
    with subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        env={**os.environ, DEMO_DELAY_ENV: str(delay)},
    ) as process:
        try:
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
            try:
                stdout, stderr = process.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()
                raise
            assert process.returncode == 0, (stdout, stderr)


def worker_group(parent_pid):
    processes = subprocess.check_output(
        ["ps", "-ax", "-ww", "-o", "pid=,ppid=,pgid=,args="], text=True,
    )
    for line in processes.splitlines():
        pid, ppid, pgid, *command = line.split()
        if int(ppid) == parent_pid and command[1:4] == ["-m", "backend", "worker-task"]:
            return int(pid), int(pgid)
    return None


def test_worker_executes_demo_rework_and_checkpoints(tmp_path, monkeypatch):
    # Simulate startup diagnostics on each actual worker-task subprocess.
    (tmp_path / "sitecustomize.py").write_text(
        'import sys\n'
        'if sys.orig_argv[1:4] == ["-m", "backend", "worker-task"]:\n'
        '    print("worker-task diagnostic")\n',
        encoding="utf-8",
    )
    python_paths = [str(tmp_path)]
    if existing_path := os.environ.get("PYTHONPATH"):
        python_paths.append(existing_path)
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(python_paths))
    store = seeded_store(tmp_path, "bug")
    with running_worker(worker_command(store.path), delay=0.5) as parent:
        pid, pgid = wait_for(lambda: worker_group(parent.pid))
        assert pid == pgid
        assert pid != parent.pid
        wait_for(lambda: any(e.type == EventType.RUN_CHECKPOINTED for e in store.read(PROJECT)))
        assert task_state(store, BUG_TASK) == "SUCCEEDED"

    events = store.read(PROJECT)
    claims = [e for e in events if e.type == EventType.TASK_CLAIMED]
    assert [e.task_id for e in claims] == [BUG_TASK, BUG_TASK]
    assert all(e.schema_version == 1 for e in events)
    assert store.rebuild(PROJECT).sequence == events[-1].sequence
    with store._transaction() as db:
        assert db.execute("SELECT COUNT(*) FROM execution_reservations WHERE active").fetchone()[0] == 0
        assert db.execute("SELECT MAX(sequence) FROM checkpoints").fetchone()[0] == events[-1].sequence


def test_stop_command_can_write_while_owned_child_runs(tmp_path):
    store = seeded_store(tmp_path, "coverage", "bug")
    policy_path = tmp_path / "policy.toml"
    policy_path.write_text(DEFAULT_POLICY_PATH.read_text().replace(
        "max_concurrent_runs = 2", "max_concurrent_runs = 1",
    ))
    # Give the independent writer a short SQLite busy timeout so a transaction
    # spanning the adapter delay would raise instead of passing after the child exits.
    command_store = EventStore(store.path, reduce_tick)

    def fast_connection():
        db = sqlite3.connect(command_store.path, timeout=0.25, isolation_level=None)
        db.row_factory = sqlite3.Row
        return db

    command_store._connect = fast_connection
    with running_worker(worker_command(store.path, policy_path), delay=3) as parent:
        wait_for(lambda: any(
            e.type == EventType.TOOL_STARTED and e.task_id == COVERAGE_TASK
            and e.payload["operation"] == "implement" for e in store.read(PROJECT)
        ))
        pid, pgid = wait_for(lambda: worker_group(parent.pid))
        assert pid == pgid
        stopped = Coordinator(command_store, PROJECT).project_command("stop", idempotency_key="test-stop")
        assert stopped.type == EventType.SYSTEM_PAUSED
        assert task_state(store, COVERAGE_TASK) == "RUNNING"
        assert worker_group(parent.pid) == (pid, pgid)
        wait_for(lambda: task_state(store, COVERAGE_TASK) == "SUCCEEDED")
        assert task_state(store, BUG_TASK) == "PROPOSED"
        completed = next(e for e in store.read(PROJECT) if e.type == EventType.TOOL_COMPLETED
                         and e.task_id == COVERAGE_TASK and e.payload["operation"] == "implement")
        assert stopped.sequence < completed.sequence


def test_second_worker_cannot_open_the_same_database(tmp_path):
    store = seeded_store(tmp_path, "coverage")
    alias = tmp_path / "alias.sqlite3"
    alias.symlink_to(store.path)
    with running_worker(worker_command(store.path), delay=1) as parent:
        wait_for(lambda: worker_group(parent.pid))
        second = subprocess.run(worker_command(alias), capture_output=True, text=True, timeout=5)
        assert second.returncode == 1
        assert json.loads(second.stdout)["error"] == "WorkerAlreadyRunning"
        wait_for(lambda: task_state(store, COVERAGE_TASK) == "SUCCEEDED")
