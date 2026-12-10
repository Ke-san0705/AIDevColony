"""Exercise the CLI, child processes and independent SQLite connections together."""

import json
import os
import signal
import sqlite3
import subprocess
import sys
from contextlib import contextmanager
from time import monotonic, sleep

import pytest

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


def worker_command(path, policy_path=DEFAULT_POLICY_PATH, *, grace=0.3, drain=2):
    return [
        sys.executable, "-m", "backend", "worker", "--db", str(path), "--policy", str(policy_path),
        "--state-poll-seconds", "0.05", "--term-grace-seconds", str(grace), "--pause-drain-seconds", str(drain),
    ]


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


def running_task(store, parent):
    wait_for(lambda: any(
        e.type == EventType.TOOL_STARTED and e.task_id == COVERAGE_TASK
        and e.payload["operation"] == "implement" for e in store.read(PROJECT)
    ))
    pid, pgid = wait_for(lambda: worker_group(parent.pid))
    assert pid == pgid
    return pid


def group_gone(pgid):
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return True
    return False


def assert_reconciled(store, reason):
    checkpoint = wait_for(lambda: next((
        e for e in store.read(PROJECT) if e.type == EventType.RUN_CHECKPOINTED
        and e.payload.get("reason") == reason
    ), None))
    assert checkpoint.payload["recovered"] == 1
    with store._transaction() as db:
        row = db.execute("SELECT state, lease, assignee FROM tasks WHERE task_id = ?", (COVERAGE_TASK,)).fetchone()
        assert tuple(row) == ("RETRY_WAIT", None, None)
        assert db.execute("SELECT active FROM execution_reservations WHERE reservation_id = ?",
                          (checkpoint.run_id,)).fetchone()[0] == 0
        assert db.execute("SELECT MAX(sequence) FROM checkpoints").fetchone()[0] == checkpoint.sequence
    events = store.read(PROJECT)
    assert all(e.schema_version == 1 for e in events)
    decision = next(e for e in events if e.type == EventType.DECISION_MADE and e.payload.get("reason") == reason)
    assert decision.source == "coordinator"
    assert decision.task_id == COVERAGE_TASK
    changed = next(e for e in events if e.type == EventType.TASK_STATE_CHANGED
                   and e.task_id == COVERAGE_TASK and e.payload["to"] == "RETRY_WAIT")
    assert changed.sequence < decision.sequence < checkpoint.sequence
    return checkpoint


def test_stop_reaps_owned_child_and_requires_explicit_resume(tmp_path):
    store = seeded_store(tmp_path, "coverage")
    # Use a short busy timeout on the independent operator connection.
    command_store = EventStore(store.path, reduce_tick)

    def fast_connection():
        db = sqlite3.connect(command_store.path, timeout=0.25, isolation_level=None)
        db.row_factory = sqlite3.Row
        return db

    command_store._connect = fast_connection
    coordinator = Coordinator(command_store, PROJECT)
    with running_worker(worker_command(store.path), delay=3) as parent:
        pgid = running_task(store, parent)
        stopped = coordinator.project_command("stop", idempotency_key="test-stop")
        assert stopped.type == EventType.SYSTEM_PAUSED
        checkpoint = assert_reconciled(store, "project_stop")
        assert stopped.sequence < checkpoint.sequence
        assert group_gone(pgid)
        assert parent.poll() is None

        sleep(0.25)
        assert task_state(store, COVERAGE_TASK) == "RETRY_WAIT"
        # A state-only change must not release the explicit-resume gate.
        with store._transaction(write=True) as db:
            db.execute("UPDATE projects SET state = 'RUNNING' WHERE project_id = ?", (PROJECT,))
        sleep(0.25)
        assert task_state(store, COVERAGE_TASK) == "RETRY_WAIT"
        assert not any(e.type == EventType.TASK_CLAIMED and e.sequence > stopped.sequence
                       for e in store.read(PROJECT))
        resumed = coordinator.project_command("resume", idempotency_key="test-resume")
        assert resumed.type == EventType.SYSTEM_RESUMED
        wait_for(lambda: task_state(store, COVERAGE_TASK) == "SUCCEEDED")
        claims = [e for e in store.read(PROJECT) if e.type == EventType.TASK_CLAIMED and e.task_id == COVERAGE_TASK]
        assert len(claims) == 2
        assert claims[0].sequence < stopped.sequence < resumed.sequence < claims[1].sequence


def test_stop_and_resume_between_polls_still_reaps_owned_child(tmp_path):
    store = seeded_store(tmp_path, "coverage")
    coordinator = Coordinator(store, PROJECT)
    with running_worker(worker_command(store.path), delay=3) as parent:
        pgid = running_task(store, parent)
        parent.send_signal(signal.SIGSTOP)
        try:
            assert os.waitid(os.P_PID, parent.pid, os.WSTOPPED).si_status == signal.SIGSTOP
            coordinator.project_command("stop", idempotency_key="rapid-stop")
            resumed = coordinator.project_command("resume", idempotency_key="rapid-resume")
        finally:
            parent.send_signal(signal.SIGCONT)
        wait_for(lambda: task_state(store, COVERAGE_TASK) == "SUCCEEDED")
        assert group_gone(pgid)
        events = store.read(PROJECT)
        reclaimed = next(e for e in events if e.type == EventType.RUN_CHECKPOINTED
                         and e.payload.get("reason") == "project_stop")
        claims = [e for e in events if e.type == EventType.TASK_CLAIMED and e.task_id == COVERAGE_TASK]
        assert len(claims) == 2
        assert claims[0].sequence < resumed.sequence < reclaimed.sequence < claims[1].sequence


@pytest.mark.skipif(sys.platform != "linux", reason="Linux subreaper and procfs")
@pytest.mark.parametrize("stubborn_descendant", [False, True])
def test_stop_escalates_and_reaps_sigterm_ignoring_process(tmp_path, monkeypatch, stubborn_descendant):
    marker = tmp_path / "stubborn"
    ignore_term = (
        "import os, signal; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
        f"open({str(marker)!r}, 'w').write(str(os.getpid()))"
    )
    if stubborn_descendant:
        descendant_code = ignore_term + "; import time; time.sleep(60)"
        startup = f"subprocess.Popen([sys.executable, '-S', '-c', {descendant_code!r}])"
    else:
        startup = ignore_term
    (tmp_path / "sitecustomize.py").write_text(
        "import subprocess, sys\n"
        "if sys.orig_argv[1:4] == ['-m', 'backend', 'worker-task']:\n"
        f"    {startup}\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(filter(None, [str(tmp_path), os.getenv("PYTHONPATH")])))
    store = seeded_store(tmp_path, "coverage")
    with running_worker(worker_command(store.path, grace=0.5), delay=20) as parent:
        pgid = running_task(store, parent)
        stubborn_pid = int(wait_for(lambda: marker.read_text() if marker.exists() else None))
        assert (stubborn_pid != pgid) == stubborn_descendant
        assert os.getpgid(stubborn_pid) == pgid
        Coordinator(store, PROJECT).project_command("stop", idempotency_key="stop-stubborn")
        assert_reconciled(store, "project_stop")
        assert group_gone(pgid)
        assert not os.path.exists(f"/proc/{stubborn_pid}")
        parent.terminate()
        assert parent.wait(timeout=5) == 0
        assert f"escalated owned process group {pgid} to SIGKILL" in parent.stderr.read()


@pytest.mark.parametrize("drain", [0.25, 3])
def test_pause_drains_until_deadline(tmp_path, drain):
    store = seeded_store(tmp_path, "coverage")
    with running_worker(worker_command(store.path, drain=drain), delay=1) as parent:
        pgid = running_task(store, parent)
        paused = Coordinator(store, PROJECT).project_command("pause", idempotency_key="pause")
        assert paused.payload["to"] == "PAUSED"
        if drain < 1:
            sleep(0.1)
            assert not group_gone(pgid)
            assert_reconciled(store, "pause_timeout")
        else:
            wait_for(lambda: any(e.type == EventType.RUN_CHECKPOINTED for e in store.read(PROJECT)))
            assert task_state(store, COVERAGE_TASK) == "SUCCEEDED"
        assert group_gone(pgid)
        assert parent.poll() is None


def test_parent_sigterm_reaps_and_reconciles_before_exit(tmp_path):
    store = seeded_store(tmp_path, "coverage")
    with running_worker(worker_command(store.path), delay=20) as parent:
        pgid = running_task(store, parent)
        parent.send_signal(signal.SIGTERM)
        assert parent.wait(timeout=5) == 0
        assert group_gone(pgid)
        assert_reconciled(store, "worker_shutdown")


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
