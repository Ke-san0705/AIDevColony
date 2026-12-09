"""Reproduce P5-03 on Linux with real processes, SQLite and local Git."""

import json
import os
import signal
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from uuid import uuid4

from backend.coordinator import Coordinator, StaleLease
from backend.event_store import EventStore
from backend.events import EventDraft, EventType
from backend.state_machine import OrganizationState, TaskState
from backend.state_sync import STATE_DB, STATE_REF, synced_database
from backend.tick import reduce_tick

PROJECT = "local-demo"
AGENT = "archive-worker"
TASK = "archive-fixture"
REPO = Path(__file__).resolve().parents[2]
FIXTURE = "fixtures/demo-repo"


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], timeout=15)


def digest(data):
    return sha256(data).hexdigest()


def worker(stage, root):
    remote = str(root / "state.git")
    pending = root / "fixture.tar.partial"
    run_id = str(uuid4())
    with synced_database(remote, None) as db_path:
        store = EventStore(db_path, reduce_tick)
        coordinator = Coordinator(store, PROJECT)

        def event(kind, payload):
            return store.append(EventDraft(
                schema_version=1, event_id=str(uuid4()), timestamp=datetime.now(UTC),
                type=kind, project_id=PROJECT, task_id=TASK, agent_id=AGENT,
                run_id=run_id, source="p5-archive-worker", mode="demo", payload=payload,
            ))

        if stage == "interrupt":
            source = git(REPO, "rev-parse", "HEAD").decode().strip()
            archive = git(REPO, "archive", source, FIXTURE)
            coordinator.propose_task(TASK, dedupe_key=TASK)
        else:
            saved = next(
                entry for entry in store.read(PROJECT)
                if entry.type == EventType.RUN_CHECKPOINTED and entry.source == "p5-archive-worker"
            )
            source = saved.payload["source_commit"]
            archive = git(REPO, "archive", source, FIXTURE)
            assert digest(archive) == saved.payload["archive_sha256"]
            assert coordinator.recover_expired() == [TASK]

        coordinator.transition_task(TASK, TaskState.READY, idempotency_key=f"{stage}:ready")
        lease = coordinator.claim_next(
            AGENT, ttl=timedelta(seconds=3 if stage == "interrupt" else 30),
            idempotency_key=f"{stage}:claim",
        )
        assert lease is not None and lease.task_id == TASK

        def advance(target, fence=lease.fencing_token):
            coordinator.transition_task(
                TASK, target, agent_id=AGENT, fencing_token=fence,
                idempotency_key=f"{stage}:{target}:{fence}",
            )

        metadata = {"source_commit": source, "archive_sha256": digest(archive),
                    "fence": lease.fencing_token, "expires_at": lease.expires_at}
        if stage == "resume":
            try:
                advance(TaskState.RUNNING, saved.payload["fence"])
            except StaleLease:
                metadata["stale_fence_rejected"] = True
            else:
                raise AssertionError("the interrupted worker's fence was accepted")

        advance(TaskState.RUNNING)
        if stage == "resume":
            assert pending.read_bytes() == archive[:len(archive) // 2]
            pending.write_bytes(archive)
            advance(TaskState.VERIFYING)
            assert digest(pending.read_bytes()) == saved.payload["archive_sha256"]
            event(EventType.VERIFICATION_COMPLETED, {"passed": True, **metadata})
            advance(TaskState.REVIEWING)
            advance(TaskState.INTEGRATING)
            pending.replace(root / "fixture.tar")
            event(EventType.INTEGRATION_COMPLETED, metadata)
            advance(TaskState.SUCCEEDED)
        checkpoint = event(EventType.RUN_CHECKPOINTED, {"stage": stage, **metadata})
        assert store.checkpoint(PROJECT).sequence == checkpoint.sequence

    # Interrupt after the RUNNING checkpoint has been published to adc-state.
    # Leave only a partial archive to exercise recovery before publication.
    if stage == "interrupt":
        pending.write_bytes(archive[:len(archive) // 2])
    print(json.dumps({"run_id": run_id, "checkpoint_sequence": checkpoint.sequence, **metadata}), flush=True)
    if stage == "interrupt":
        os.kill(os.getpid(), signal.SIGKILL)


def verify(root):
    remote = root / "state.git"
    git(root, "init", "--bare", "--initial-branch=adc-state", str(remote))
    seed = root / "seed.sqlite3"
    store = EventStore(seed, reduce_tick)
    store.create_project(PROJECT, repo_ref="local/demo", default_branch="main",
                         goal="Verify archive recovery", state=OrganizationState.RUNNING)
    with store._transaction(write=True) as db:
        db.execute(
            "INSERT INTO agents (project_id, agent_id, provider, model, status) VALUES (?, ?, ?, ?, ?)",
            (PROJECT, AGENT, "local", "git-archive", "idle"),
        )

    runs = []
    previous = []
    env = {**os.environ, "GIT_AUTHOR_NAME": "ADC P5 validation",
           "GIT_COMMITTER_NAME": "ADC P5 validation", "GIT_AUTHOR_EMAIL": "adc@example.invalid",
           "GIT_COMMITTER_EMAIL": "adc@example.invalid"}

    def run(label, args, expected=0):
        nonlocal previous
        with subprocess.Popen(
            [sys.executable, "-m", *args], cwd=REPO, env=env,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        ) as process:
            try:
                output, errors = process.communicate(timeout=30)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()
                raise
            assert process.returncode == expected, (label, process.returncode, output, errors)

        tip = git(remote, "rev-parse", STATE_REF).decode().strip()
        if runs:
            assert git(remote, "rev-parse", f"{tip}^").decode().strip() == runs[-1]["state_commit"]
        snapshot = root / f"{label}.sqlite3"
        snapshot.write_bytes(git(remote, "show", f"{tip}:{STATE_DB}"))
        published = EventStore(snapshot, reduce_tick, read_only=True)
        summary = json.loads(output)
        current = published.read(PROJECT)
        sequence = summary["checkpoint_sequence"]
        assert len(current) > len(previous) and current[:len(previous)] == previous
        assert [e.sequence for e in current] == list(range(1, sequence + 1))
        rebuilt = published.rebuild(PROJECT)
        assert rebuilt.sequence == sequence
        assert rebuilt == published.rebuild(PROJECT, from_checkpoint=False)
        assert current[-1].type == EventType.RUN_CHECKPOINTED
        assert (current[-1].run_id or current[-1].correlation_id) == (
            summary.get("run_id") or summary["tick_id"]
        )
        with published._transaction() as db:
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            task = db.execute("SELECT state, attempts, lease FROM tasks WHERE task_id = ?", (TASK,)).fetchone()
        runs.append({"phase": label, "pid": process.pid, "exit_code": process.returncode,
                     "state_commit": tip, "task": dict(task) if task else None, **summary})
        previous = current
        return runs[-1]

    tick = ["backend", "tick", "--state-remote", str(remote), "--project", PROJECT, "--agent", AGENT]
    worker_args = ["docs.ci.verify_tick_recovery", str(root)]
    first = run("first-tick", [*tick, "--db", str(seed)])
    seed.unlink()
    interrupted = run("interrupted-worker", [*worker_args, "interrupt"], -signal.SIGKILL)
    assert interrupted["task"]["state"] == TaskState.RUNNING
    assert not (root / "fixture.tar").exists()
    partial_sha = digest((root / "fixture.tar.partial").read_bytes())
    assert partial_sha != interrupted["archive_sha256"]
    sleep(max(0, interrupted["expires_at"] - datetime.now(UTC).timestamp()) + 0.05)
    resumed = run("resumed-worker", [*worker_args, "resume"])
    assert resumed["fence"] == interrupted["fence"] + 1
    assert resumed["task"] == {"state": TaskState.SUCCEEDED, "attempts": 2, "lease": None}
    final = run("final-tick", tick)
    assert final["task"] == resumed["task"]
    assert [e.payload.get("to") for e in previous if e.type == EventType.TASK_STATE_CHANGED] == [
        "READY", "RUNNING", "RETRY_WAIT", "READY", "RUNNING",
        "VERIFYING", "REVIEWING", "INTEGRATING", "SUCCEEDED",
    ]
    assert [e.payload["reason"] for e in previous if e.payload.get("to") == "RETRY_WAIT"] == [
        "lease_expired",
    ]
    assert sum(e.type == EventType.INTEGRATION_COMPLETED for e in previous) == 1
    assert not any(e.type in {EventType.TOOL_STARTED, EventType.TOOL_COMPLETED} for e in previous)
    assert first["reason"] == final["reason"] == "no_candidate"
    assert first["processed"] == final["processed"] == 0
    assert len({entry["pid"] for entry in runs}) == len(runs)
    assert not (root / "fixture.tar.partial").exists()
    final_sha = digest((root / "fixture.tar").read_bytes())
    assert final_sha == resumed["archive_sha256"] == interrupted["archive_sha256"]
    return {"runs": runs, "partial_sha256": partial_sha, "final_sha256": final_sha,
            "events": [event.model_dump(mode="json", exclude_none=True) for event in previous]}


if __name__ == "__main__":
    if len(sys.argv) == 1:
        with TemporaryDirectory(prefix="adc-p5-03-") as directory:
            print(json.dumps(verify(Path(directory)), indent=2))
    else:
        worker(sys.argv[2], Path(sys.argv[1]))
