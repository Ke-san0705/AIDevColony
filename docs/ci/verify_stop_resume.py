"""Verify P5-04 with separate local invocations and a disposable adc-state."""

import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.coordinator import Coordinator
from backend.event_store import EventStore
from backend.events import EventType
from backend.execution_control import ExecutionControl, ExecutionStopped
from backend.policy import Operation, load_policy
from backend.state_machine import OrganizationState, TaskState
from backend.state_sync import STATE_DB, STATE_REF, synced_database
from backend.tick import reduce_tick
from docs.ci.verify_tick_recovery import AGENT, PROJECT, REPO, git

TASK = "new-task"
STOPPED_TASK = "stopped-task"


def operate(remote, action):
    with synced_database(str(remote), None) as path:
        store = EventStore(path, reduce_tick)
        coordinator = Coordinator(store, PROJECT)
        if action in ("submit", "submit-stopped"):
            task = TASK if action == "submit" else STOPPED_TASK
            coordinator.propose_task(task, dedupe_key=task)
            coordinator.transition_task(task, TaskState.READY, idempotency_key=f"ready:{task}")
        elif action == "probe":
            assert coordinator.claim_next(
                AGENT, ttl=timedelta(seconds=30), idempotency_key="stopped-claim",
            ) is None
            try:
                ExecutionControl(store, PROJECT, load_policy()).reserve(
                    "stopped-probe", Operation("local/demo", "main", "provider_call"),
                    provider_calls=1,
                )
            except ExecutionStopped:
                return {"claim": None, "reserve": "ExecutionStopped"}
            raise AssertionError("reservation accepted while stopped")
        else:
            return coordinator.project_command(action, idempotency_key=action).model_dump(mode="json")


def verify(root):
    remote = root / "state.git"
    git(root, "init", "--bare", "--initial-branch=adc-state", str(remote))
    seed = root / "seed.sqlite3"
    store = EventStore(seed, reduce_tick)
    store.create_project(PROJECT, repo_ref="local/demo", default_branch="main",
                         goal="Verify persistent admission", state=OrganizationState.RUNNING)
    with store._transaction(write=True) as db:
        db.execute(
            "INSERT INTO agents (project_id, agent_id, provider, model, status) VALUES (?, ?, ?, ?, ?)",
            (PROJECT, AGENT, "mock", "local-validation", "idle"),
        )

    env = {**os.environ, "GIT_AUTHOR_NAME": "ADC P5 validation",
           "GIT_COMMITTER_NAME": "ADC P5 validation", "GIT_AUTHOR_EMAIL": "adc@example.invalid",
           "GIT_COMMITTER_EMAIL": "adc@example.invalid"}
    tick = ["backend", "tick", "--state-remote", str(remote), "--project", PROJECT, "--agent", AGENT]
    operator = ["docs.ci.verify_stop_resume", str(remote)]
    runs = []
    previous = []

    def run(phase, args, task_id=TASK):
        nonlocal previous
        with subprocess.Popen(
            [sys.executable, "-m", *args], cwd=REPO, env=env, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        ) as process:
            try:
                output, errors = process.communicate(timeout=30)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()
                raise
            assert process.returncode == 0, (phase, output, errors)
        tip = git(remote, "rev-parse", STATE_REF).decode().strip()
        if runs and tip != runs[-1]["state_commit"]:
            assert git(remote, "rev-parse", f"{tip}^").decode().strip() == runs[-1]["state_commit"]
        snapshot = root / f"{phase}.sqlite3"
        snapshot.write_bytes(git(remote, "show", f"{tip}:{STATE_DB}"))
        published = EventStore(snapshot, reduce_tick, read_only=True)
        current = published.read(PROJECT)
        assert current[:len(previous)] == previous
        assert [event.sequence for event in current] == list(range(1, len(current) + 1))
        new = current[len(previous):]
        previous = current
        with published._transaction() as db:
            project = db.execute("SELECT state FROM projects WHERE project_id = ?", (PROJECT,)).fetchone()
            task = db.execute("SELECT state, attempts, lease FROM tasks WHERE project_id = ? AND task_id = ?",
                              (PROJECT, task_id)).fetchone()
        result = json.loads(output)
        runs.append({"phase": phase, "pid": process.pid, "exit_code": process.returncode,
                     "state_commit": tip, "project": project["state"], "task": dict(task) if task else None,
                     "result": result, "sequences": [event.sequence for event in new]})
        if args[0] == "backend":
            assert new[-1].type == EventType.RUN_CHECKPOINTED
            assert new[-1].correlation_id == result["tick_id"]
            assert new[-1].sequence == result["checkpoint_sequence"] == published.rebuild(PROJECT).sequence
        return runs[-1], new

    def wait(phase, args):
        row, events = run(phase, args)
        result = row["result"]
        assert (result["state"], result["reason"], result["processed"]) == ("WAITING", "no_candidate", 0)
        assert [event.type for event in events] == [EventType.RUN_CHECKPOINTED]

    wait("empty", [*tick, "--db", str(seed)])
    seed.unlink()
    wait("still-empty", tick)
    run("submit", [*operator, "submit"])
    after_input, events = run("after-input", tick)
    assert after_input["result"]["processed"] == 1
    assert after_input["task"] == {"state": "SUCCEEDED", "attempts": 1, "lease": None}
    assert sum(event.type == EventType.TASK_CLAIMED for event in events) == 1

    # Exercise STOPPED with a different task that is already eligible. The
    # operator and the new tick communicate only via the published state DB.
    cleanup = verify_stopped(remote, operator, tick, run)
    assert len({row["pid"] for row in runs}) == len(runs)
    return {"runs": runs, "owned_process": cleanup,
            "events": [event.model_dump(mode="json", exclude_none=True) for event in previous]}


def verify_stopped(remote, operator, tick, run):
    # Keep a real owned read-only Git process open across the stop. Its owner
    # (this harness) performs graceful cleanup after observing the saved flag.
    with subprocess.Popen(
        ["git", "-C", str(remote), "cat-file", "--batch"],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
    ) as owned:
        try:
            assert owned.poll() is None
            before_stop = datetime.now(UTC).isoformat()
            stopped, events = run("stop", [*operator, "stop"])
            assert stopped["project"] == OrganizationState.STOPPED
            assert [event.type for event in events] == [EventType.SYSTEM_PAUSED]
            assert stopped["result"]["payload"]["command"] == "stop"
            assert owned.poll() is None
            owned.communicate(timeout=5)
            assert owned.returncode == 0
            assert not Path(f"/proc/{owned.pid}").exists()
            cleanup = {"pid": owned.pid, "alive_before_stop_at": before_stop,
                       "reaped_at": datetime.now(UTC).isoformat(), "exit_code": owned.returncode}
        finally:
            if owned.poll() is None:
                owned.kill()
                owned.wait(timeout=5)

    run("submit-while-stopped", [*operator, "submit-stopped"])
    pending = {"state": "READY", "attempts": 0, "lease": None}
    for phase in ("stopped-first", "stopped-again"):
        row, events = run(phase, tick, STOPPED_TASK)
        assert row["project"] == OrganizationState.STOPPED
        assert row["task"] == pending
        assert (row["result"]["reason"], row["result"]["processed"]) == ("project_inactive", 0)
        assert [event.type for event in events] == [EventType.RUN_CHECKPOINTED]

    probe, events = run("admission-probe", [*operator, "probe"], STOPPED_TASK)
    assert probe["result"] == {"claim": None, "reserve": "ExecutionStopped"}
    assert probe["project"] == OrganizationState.STOPPED and probe["task"] == pending and not events
    resumed, events = run("resume", [*operator, "resume"], STOPPED_TASK)
    assert resumed["project"] == OrganizationState.RUNNING and resumed["task"] == pending
    assert [event.type for event in events] == [EventType.SYSTEM_RESUMED]
    assert resumed["result"]["payload"]["command"] == "resume"
    row, events = run("after-resume", tick, STOPPED_TASK)
    assert row["result"]["processed"] == 1
    assert row["task"] == {"state": "SUCCEEDED", "attempts": 1, "lease": None}
    assert sum(event.type == EventType.TASK_CLAIMED for event in events) == 1
    return cleanup


if __name__ == "__main__":
    if len(sys.argv) == 1:
        with TemporaryDirectory(prefix="adc-p5-04-") as directory:
            print(json.dumps(verify(Path(directory)), indent=2))
    else:
        print(json.dumps(operate(Path(sys.argv[1]), sys.argv[2])))
