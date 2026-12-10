"""Exercise the CLI, child processes and independent SQLite connections together."""

import json
import os
import signal
import sqlite3
import subprocess
import sys
from contextlib import contextmanager
from datetime import UTC, datetime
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


def wait_for(predicate, *, timeout=10):
    deadline = monotonic() + timeout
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


def ac07_observation(phase, **fields):
    # Emit only allowlisted observations. The worker command line includes lease data.
    print("AC-07 " + json.dumps({
        "phase": phase, "observed_at": datetime.now(UTC).isoformat(), **fields,
    }), flush=True)


def test_ac07_demo_worker_stop_reclaim_resume(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    demo_delay = 30
    term_grace = 3
    stopped_window = 1
    ac07_observation("start", mode="demo", adapter="mock", demo_delay_seconds=demo_delay,
                     term_grace_seconds=term_grace, state_poll_seconds=0.05)
    store = seeded_store(tmp_path, "coverage")
    coordinator = Coordinator(EventStore(store.path, reduce_tick), PROJECT)
    with running_worker(worker_command(store.path, grace=term_grace), delay=demo_delay) as parent:
        child_pid = running_task(store, parent)
        assert os.getpgid(child_pid) == child_pid
        assert task_state(store, COVERAGE_TASK) == "RUNNING"
        ac07_observation("running", worker_pid=parent.pid, child_pid=child_pid,
                         pgid=child_pid, task_id=COVERAGE_TASK, state="RUNNING")

        stop_started = monotonic()
        ac07_observation("stop_requested")
        stopped = coordinator.project_command("stop", idempotency_key="ac07-stop")
        assert stopped.type == EventType.SYSTEM_PAUSED
        assert stopped.payload["command"] == "stop"
        assert stopped.payload["to"] == "STOPPED"
        ac07_observation("stop_committed", sequence=stopped.sequence,
                         event_at=stopped.timestamp.isoformat(), **stopped.payload)

        wait_for(lambda: group_gone(child_pid), timeout=term_grace)
        elapsed = monotonic() - stop_started
        assert elapsed <= term_grace
        with pytest.raises(ProcessLookupError):
            os.kill(child_pid, 0)
        assert worker_group(parent.pid) is None
        assert parent.poll() is None
        ac07_observation("child_reaped", child_pid=child_pid, pgid=child_pid,
                         pid_absent=True, group_absent=True, worker_has_no_task_child=True,
                         elapsed_since_stop_seconds=elapsed)

        checkpoint = assert_reconciled(store, "project_stop")
        assert stopped.sequence < checkpoint.sequence
        ac07_observation("reconciled", state="RETRY_WAIT", lease_present=False,
                         assignee_present=False, reservation_active=False,
                         checkpoint_sequence=checkpoint.sequence,
                         checkpoint_event_at=checkpoint.timestamp.isoformat())

        window_started = monotonic()
        sleep(stopped_window)
        with store._transaction() as db:
            state = db.execute("SELECT state FROM projects WHERE project_id = ?", (PROJECT,)).fetchone()[0]
        assert state == "STOPPED"
        assert task_state(store, COVERAGE_TASK) == "RETRY_WAIT"
        assert parent.poll() is None
        assert worker_group(parent.pid) is None
        assert group_gone(child_pid)
        assert not any(e.type == EventType.TASK_CLAIMED
                       for e in store.read(PROJECT, after=stopped.sequence))
        ac07_observation("held_stopped", state=state, new_claims=0,
                         window_seconds=monotonic() - window_started)

        ac07_observation("resume_requested")
        resumed = coordinator.project_command("resume", idempotency_key="ac07-resume")
        assert resumed.type == EventType.SYSTEM_RESUMED
        assert resumed.payload == {"command": "resume", "from": "STOPPED", "to": "RUNNING"}
        ac07_observation("resume_committed", sequence=resumed.sequence,
                         event_at=resumed.timestamp.isoformat(), **resumed.payload)
        retry_pid, retry_pgid = wait_for(lambda: worker_group(parent.pid))
        assert retry_pid == retry_pgid
        ac07_observation("retry_child", worker_pid=parent.pid, child_pid=retry_pid, pgid=retry_pgid)
        completed = wait_for(lambda: next((
            e for e in store.read(PROJECT, after=resumed.sequence)
            if e.type == EventType.RUN_CHECKPOINTED and e.payload.get("reason") == "task_complete"
        ), None), timeout=demo_delay + 10)
        assert task_state(store, COVERAGE_TASK) == "SUCCEEDED"
        assert group_gone(retry_pgid)
        assert parent.poll() is None

        events = store.read(PROJECT)
        assert all(e.schema_version == 1 and e.mode == "demo" for e in events)
        claims = [e for e in events if e.type == EventType.TASK_CLAIMED]
        assert [e.task_id for e in claims] == [COVERAGE_TASK, COVERAGE_TASK]
        first, retry = claims
        assert first.sequence < stopped.sequence < checkpoint.sequence < resumed.sequence
        transitions = {
            (e.payload["from"], e.payload["to"]): e.sequence for e in events
            if e.type == EventType.TASK_STATE_CHANGED and e.task_id == COVERAGE_TASK
        }
        assert first.sequence < next(
            e.sequence for e in events if e.type == EventType.TASK_STATE_CHANGED
            and e.task_id == COVERAGE_TASK and e.payload["to"] == "RUNNING"
        ) < stopped.sequence
        assert stopped.sequence < transitions["RUNNING", "RETRY_WAIT"] < checkpoint.sequence
        assert resumed.sequence < retry.sequence < transitions["INTEGRATING", "SUCCEEDED"] < completed.sequence
        ac07_observation("completed", state="SUCCEEDED", claims_after_resume=1,
                         retry_group_absent=True, checkpoint_sequence=completed.sequence)
        for event in events:
            details = {key: event.payload[key] for key in ("from", "to", "command", "reason")
                       if key in event.payload}
            ac07_observation("event", sequence=event.sequence, event_type=event.type,
                             event_at=event.timestamp.isoformat(), task_id=event.task_id, **details)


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


def state_git(repository, *args):
    return subprocess.check_output(["git", "-C", str(repository), *args], timeout=10).decode().strip()


@pytest.fixture
def worker_state_remote(tmp_path, monkeypatch):
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "ADC Test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "adc@example.invalid")
    remote = tmp_path / "worker-remote.git"
    state_git(tmp_path, "init", "--bare", str(remote))
    return remote


def restore_state(remote, path):
    return subprocess.run(
        [sys.executable, "-m", "backend", "restore-state", "--db", str(path), "--state-remote", str(remote)],
        capture_output=True, text=True, timeout=10,
    )


def test_worker_publishes_throttled_checkpoints_and_restores(tmp_path, worker_state_remote):
    remote = worker_state_remote
    ref = "refs/heads/adc-state"
    store = seeded_store(tmp_path, "coverage")
    coordinator = Coordinator(store, PROJECT)
    coordinator.project_command("stop", idempotency_key="test:initial-stop")
    command = worker_command(store.path) + [
        "--state-remote", str(remote), "--state-tip", "absent", "--state-sync-seconds", "2",
    ]
    tip_path = store.path.with_name(f"{store.path.name}.adc-state-tip")

    def tip():
        if tip_path.is_file():
            value = tip_path.read_text().strip()
            return value if value != "absent" else None
        return None

    with running_worker(command, delay=0) as parent:
        initial = wait_for(tip)
        assert state_git(remote, "rev-parse", ref) == initial
        coordinator.project_command("resume", idempotency_key="test:resume")
        checkpoint = wait_for(lambda: next((
            e for e in store.read(PROJECT) if e.type == EventType.RUN_CHECKPOINTED
            and e.payload.get("reason") == "task_complete"
        ), None))
        assert tip() == initial
        complete = wait_for(lambda: tip() if tip() != initial else None)
        assert parent.poll() is None
        assert state_git(remote, "rev-parse", f"{complete}^") == initial

        stopped = coordinator.project_command("stop", idempotency_key="test:stop")
        final = wait_for(lambda: tip() if tip() != complete else None)
        assert state_git(remote, "rev-parse", f"{final}^") == complete

    restored_path = tmp_path / "restored" / "state.sqlite3"
    result = restore_state(remote, restored_path)
    assert result.returncode == 0, result.stdout
    assert json.loads(result.stdout) == {"state_tip": final}
    restored = EventStore(restored_path, reduce_tick, read_only=True)
    assert restored.read(PROJECT) == store.read(PROJECT)
    assert restored.rebuild(PROJECT) == restored.rebuild(PROJECT, from_checkpoint=False)
    assert restored.rebuild(PROJECT).sequence == stopped.sequence > checkpoint.sequence
    assert task_state(restored, COVERAGE_TASK) == "SUCCEEDED"
    assert state_git(remote, "ls-tree", "--name-only", ref) == "state.sqlite3"
    assert restore_state(remote, restored_path).returncode == 1
    assert restored.read(PROJECT)[-1] == stopped


def test_worker_push_race_records_degraded_and_closes_admission(tmp_path, worker_state_remote, monkeypatch):
    from backend.state_sync import STATE_REF, synced_database

    remote = worker_state_remote
    store = seeded_store(tmp_path, "coverage")
    with synced_database(str(remote), store.path):
        pass
    base = state_git(remote, "rev-parse", STATE_REF)
    winner = state_git(remote, "commit-tree", f"{base}^{{tree}}", "-p", base, "-m", "Unexpected writer")
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    hook = hooks / "pre-push"
    # Git has read the remote ref by this point. Move it just before the
    # negotiated update so receive-pack rejects the old expected tip.
    hook.write_text(
        '#!/bin/sh\n'
        'git --git-dir="$TEST_ADC_REMOTE" update-ref refs/heads/adc-state "$TEST_ADC_WINNER" "$TEST_ADC_BASE"\n'
    )
    hook.chmod(0o700)
    count = int(os.environ.get("GIT_CONFIG_COUNT", "0"))
    monkeypatch.setenv("GIT_CONFIG_COUNT", str(count + 1))
    monkeypatch.setenv(f"GIT_CONFIG_KEY_{count}", "core.hooksPath")
    monkeypatch.setenv(f"GIT_CONFIG_VALUE_{count}", str(hooks))
    monkeypatch.setenv("TEST_ADC_REMOTE", str(remote))
    monkeypatch.setenv("TEST_ADC_WINNER", winner)
    monkeypatch.setenv("TEST_ADC_BASE", base)

    command = worker_command(store.path) + [
        "--state-remote", str(remote), "--state-tip", base, "--state-sync-seconds", "0",
    ]
    result = subprocess.run(command, capture_output=True, text=True, timeout=10)
    assert result.returncode == 1
    assert json.loads(result.stdout)["error"] == "StateConflict"
    assert state_git(remote, "rev-parse", STATE_REF) == winner
    with store._transaction() as db:
        assert db.execute("SELECT state FROM projects WHERE project_id = ?", (PROJECT,)).fetchone()[0] == "DEGRADED"
    events = store.read(PROJECT)
    assert events[-1].type == EventType.SYSTEM_DEGRADED
    assert events[-1].payload == {"from": "RUNNING", "to": "DEGRADED", "reason": "state_sync_conflict"}
    assert all(event.type != EventType.TASK_CLAIMED for event in events)

    # A restart uses the last acknowledged tip, detects the same conflict
    # before admission, and preserves the original audit event.
    retry = subprocess.run(command[:-4], capture_output=True, text=True, timeout=10)
    assert retry.returncode == 1
    assert json.loads(retry.stdout)["error"] == "StateConflict"
    assert store.read(PROJECT) == events
    assert state_git(remote, "rev-parse", STATE_REF) == winner
