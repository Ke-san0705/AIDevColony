"""Resident demo scheduler and its lease-scoped, trusted child entry point."""

import fcntl
import json
import os
import signal
import sqlite3
import subprocess
import sys
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from math import isfinite
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

from pydantic import JsonValue

from backend.coordinator import Coordinator, Lease, StaleLease
from backend.demo import IMPLEMENTER, REVIEWER, is_seeded_task, read_fixture, record
from backend.event_store import EventStore
from backend.events import Event, EventType
from backend.execution_control import BudgetExceeded, ExecutionControl, ExecutionStopped, Reservation
from backend.mock_adapter import DEMO_MODE
from backend.policy import Operation, PolicyConfig, PolicyDenied
from backend.provider import Review
from backend.state_machine import OrganizationState, TaskState
from backend.tick import LoopState, reduce_tick, run_mock_attempt

DEFAULT_WORKER_DB = Path.home() / ".local/state/ai-dev-colony/state.sqlite3"
DEMO_DELAY_ENV = "ADC_WORKER_DEMO_DELAY_SECONDS"
_POLL_SECONDS = 0.2


class WorkerAlreadyRunning(RuntimeError):
    """The database is owned by another worker."""


def _demo_delay() -> float:
    delay = float(os.environ.get(DEMO_DELAY_ENV, "0"))
    if not isfinite(delay) or delay < 0:
        raise ValueError("demo delay must be finite and nonnegative")
    return delay


def _operation(db: sqlite3.Connection, project_id: str) -> Operation:
    project = db.execute(
        "SELECT repo_ref, default_branch FROM projects WHERE project_id = ?", (project_id,),
    ).fetchone()
    if project is None:
        raise KeyError("unknown project")
    return Operation(project["repo_ref"], project["default_branch"], "provider_call")


def run_worker_task(store: EventStore, project_id: str, policy: PolicyConfig, request: str) -> dict[str, JsonValue]:
    """Execute one attempt. Admission, retries and release belong to the parent."""
    if policy.mode != DEMO_MODE:
        raise PolicyDenied("worker-task requires demo mode")
    data = json.loads(request)
    lease = Lease(**data["lease"])
    deadline = datetime.fromtimestamp(min(data["deadline"], lease.expires_at), UTC)
    remaining = (deadline - datetime.now(UTC)).total_seconds()
    feedback = Review(**data["feedback"]) if data["feedback"] is not None else None
    delay = _demo_delay()
    coordinator = Coordinator(store, project_id, mode=policy.mode)

    def require_lease(db: sqlite3.Connection) -> None:
        row = db.execute(
            "SELECT lease FROM tasks WHERE project_id = ? AND task_id = ?", (project_id, lease.task_id),
        ).fetchone()
        if (row is None or row["lease"] is None or Lease(**json.loads(row["lease"])) != lease
                or lease.expires_at <= datetime.now(UTC).timestamp()):
            raise StaleLease("worker-task requires the current unexpired lease")

    with store._transaction() as db:
        require_lease(db)
        reservation = db.execute(
            """SELECT 1 FROM execution_reservations
               WHERE project_id = ? AND reservation_id = ? AND tick_id = ? AND active = 1""",
            (project_id, data["reservation_id"], data["cycle_id"]),
        ).fetchone()
        if reservation is None or not is_seeded_task(db, project_id, lease.task_id):
            raise PolicyDenied("worker-task requires an admitted demo task")
        operation = _operation(db, project_id)
    base = read_fixture(policy, project_id, operation)

    def emit(
        event_store: EventStore, project: str, event_type: EventType,
        payload: dict[str, JsonValue], **context: str,
    ) -> Event:
        with event_store._atomic_write() as db:
            require_lease(db)
            return record(event_store, project, event_type, payload, **context)

    def wait_for_demo(seconds: float) -> None:
        if delay:
            sleep(min(delay, seconds))

    phases: list[LoopState] = []
    state, feedback, _, _ = run_mock_attempt(
        store, coordinator, project_id, lease, base,
        deadline=monotonic() + remaining, lease_deadline=deadline,
        rework_limit=policy.max_rework_attempts, key=data["reservation_id"],
        tick_id=data["cycle_id"], run_id=data["reservation_id"], phases=phases,
        attempt=data["attempt"], feedback=feedback, before_implement=wait_for_demo,
        emit=emit, decision_before_transition=True, defer_retry=True,
    )
    return {
        "feedback": asdict(feedback) if state == LoopState.REWORK and feedback is not None else None,
        "phases": phases,
    }


@dataclass
class OwnedChild:
    process: subprocess.Popen[str]
    process_group: int
    lease: Lease
    reservation: Reservation
    cycle_id: str
    attempt: int
    phases: list[LoopState]


class Worker:
    def __init__(
        self, store: EventStore, project_id: str, agent_id: str, policy: PolicyConfig,
        policy_path: Path, lock_fd: int,
    ) -> None:
        self.store = store
        self.project_id = project_id
        self.agent_id = agent_id
        self.policy = policy
        self.policy_path = policy_path
        self.lock_fd = lock_fd
        self.coordinator = Coordinator(store, project_id, mode=policy.mode)
        self.control = ExecutionControl(store, project_id, policy)
        self.children: dict[int, OwnedChild] = {}

    def _claim(self, task_id: str, state: TaskState, reservation: Reservation, attempt: int) -> Lease:
        key = f"worker:{reservation.reservation_id}:{attempt}"
        ttl = reservation.deadline - datetime.now(UTC)
        if ttl.total_seconds() <= 0:
            raise BudgetExceeded("worker cycle deadline reached before claim")
        if state != TaskState.READY:
            self.coordinator.transition_task(task_id, TaskState.READY, idempotency_key=f"{key}:ready")
        lease = self.coordinator.claim_next(
            self.agent_id, ttl=ttl, idempotency_key=f"{key}:claim", task_id=task_id,
        )
        if lease is None:
            raise ExecutionStopped("task admission changed")
        return lease

    def _start(
        self, lease: Lease, reservation: Reservation, cycle_id: str,
        attempt: int = 0, feedback: dict[str, JsonValue] | None = None, phases: list[LoopState] | None = None,
    ) -> None:
        request = json.dumps({
            "lease": asdict(lease), "reservation_id": reservation.reservation_id,
            "deadline": reservation.deadline.timestamp(), "cycle_id": cycle_id,
            "attempt": attempt, "feedback": feedback,
        })
        try:
            process = subprocess.Popen(
                [sys.executable, "-m", "backend", "worker-task", "--db", str(self.store.path),
                 "--project", self.project_id, "--policy", str(self.policy_path), "--", request],
                stdout=subprocess.PIPE, text=True, start_new_session=True,
                pass_fds=(self.lock_fd,),
            )
        except OSError:
            self._retry_wait(lease)
            self.control.release(reservation.reservation_id)
            raise
        self.children[process.pid] = OwnedChild(
            process, process.pid, lease, reservation, cycle_id, attempt,
            phases if phases is not None else [LoopState.DISCOVER, LoopState.DELIBERATE, LoopState.PLAN],
        )

    def _retry_wait(self, lease: Lease) -> None:
        try:
            self.coordinator.transition_task(
                lease.task_id, TaskState.RETRY_WAIT, agent_id=lease.agent_id,
                fencing_token=lease.fencing_token, idempotency_key=f"worker:ended:{uuid4()}",
            )
        except StaleLease:
            # The task already finished, was reassigned, or awaits expiry recovery.
            pass

    def admit(self, cycle_id: str) -> bool:
        # Read-only poll when idle. Recheck and admit in one short write transaction.
        with self.store._transaction() as db:
            if self._candidate(db) is None:
                return False
        try:
            with self.store._atomic_write() as db:
                candidate = self._candidate(db)
                if candidate is None:
                    return False
                task_id = candidate["task_id"]
                agents = db.execute(
                    "SELECT agent_id FROM agents WHERE project_id = ? AND provider = 'mock'",
                    (self.project_id,),
                )
                if self.agent_id != IMPLEMENTER or not {IMPLEMENTER, REVIEWER}.issubset(
                    row["agent_id"] for row in agents
                ):
                    raise PolicyDenied("worker requires separate mock implementer and reviewer")
                reservation = self.control.reserve(
                    cycle_id, _operation(db, self.project_id),
                    provider_calls=2 * (1 + self.policy.max_rework_attempts),
                )
                lease = self._claim(task_id, candidate["state"], reservation, 0)
        except (BudgetExceeded, ExecutionStopped):
            return False
        self._start(lease, reservation, cycle_id)
        return True

    def _candidate(self, db: sqlite3.Connection) -> sqlite3.Row | None:
        if self.coordinator._organization_state(db) != OrganizationState.RUNNING:
            return None
        candidate = self.coordinator._next_candidate(
            db, (TaskState.PROPOSED, TaskState.READY, TaskState.RETRY_WAIT),
        )
        if candidate is not None and not is_seeded_task(db, self.project_id, candidate["task_id"]):
            raise PolicyDenied("worker requires a seeded demo task")
        return candidate

    def _retry(self, child: OwnedChild, feedback: dict[str, JsonValue]) -> bool:
        attempt = child.attempt + 1
        try:
            with self.store._atomic_write():
                lease = self._claim(child.lease.task_id, TaskState.RETRY_WAIT, child.reservation, attempt)
        except (BudgetExceeded, ExecutionStopped):
            return False
        self._start(lease, child.reservation, child.cycle_id, attempt, feedback, child.phases)
        return True

    def reap(self, *, draining: bool) -> bool:
        failed = False
        for pid, child in list(self.children.items()):
            if child.process.poll() is None:
                continue
            del self.children[pid]
            output, _ = child.process.communicate()
            reservation_id = child.reservation.reservation_id
            if child.process.returncode != 0:
                self._retry_wait(child.lease)
                self.control.release(reservation_id)
                self._checkpoint(child, "child_error", processed=0)
                failed = True
                continue
            # The child writes its result after any diagnostic output.
            result = json.loads(output.rstrip().rpartition("\n")[2])
            child.phases.extend(LoopState(phase) for phase in result["phases"])
            feedback = result["feedback"]
            if feedback is not None:
                # Keep the prior lease until the parent observes the attempt exit.
                # Otherwise the admission loop could claim the retry as a new run.
                self._retry_wait(child.lease)
                if not draining and self._retry(child, feedback):
                    continue
            self.control.release(reservation_id)
            self._checkpoint(child, "task_complete" if feedback is None else "retry_wait",
                             processed=int(feedback is None))
        return failed

    def _checkpoint(self, child: OwnedChild, reason: str, *, processed: int) -> None:
        with self.store._atomic_write():
            record(
                self.store, self.project_id, EventType.RUN_CHECKPOINTED,
                {"state": child.phases[-1], "reason": reason, "processed": processed,
                 "recovered": 0, "simulation": True, "phases": child.phases},
                source="worker", correlation_id=child.cycle_id, run_id=child.reservation.reservation_id,
            )
            self.store.checkpoint(self.project_id)

    def recover_orphaned_reservations(self) -> None:
        # Children inherit the flock. Once acquired, previous worker children
        # have exited, so only the previous worker's slots can be released here.
        with self.store._atomic_write() as db:
            _operation(db, self.project_id)
            orphaned = db.execute(
                """SELECT reservation_id FROM execution_reservations
                   WHERE project_id = ? AND active = 1 AND tick_id GLOB 'worker:*'""",
                (self.project_id,),
            ).fetchall()
            for row in orphaned:
                self.control.release(row["reservation_id"])


def run_worker(db_path: Path, project_id: str, agent_id: str, policy: PolicyConfig, policy_path: Path) -> None:
    if policy.mode != DEMO_MODE:
        raise PolicyDenied("worker requires demo mode")
    _demo_delay()
    db_path = db_path.resolve(strict=True)
    if not db_path.is_file():
        raise FileNotFoundError
    with db_path.with_name(f"{db_path.name}.worker.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise WorkerAlreadyRunning from error
        stopping = False

        def stop_admitting(signum, frame):
            nonlocal stopping
            stopping = True

        previous = {sig: signal.signal(sig, stop_admitting) for sig in (signal.SIGINT, signal.SIGTERM)}
        worker = None
        failed = False
        try:
            worker = Worker(EventStore(db_path, reduce_tick), project_id, agent_id, policy,
                            policy_path.resolve(), lock.fileno())
            worker.recover_orphaned_reservations()
            next_recovery = 0.0
            while not stopping:
                if worker.reap(draining=False):
                    failed = True
                    break
                if not worker.children and monotonic() >= next_recovery:
                    worker.coordinator.recover_expired()
                    next_recovery = monotonic() + 1
                cycle_id = f"worker:{uuid4()}"
                slots = policy.max_concurrent_runs - len(worker.children)
                for _ in range(min(slots, policy.max_tasks_per_tick)):
                    if stopping or not worker.admit(cycle_id):
                        break
                sleep(_POLL_SECONDS)
        finally:
            try:
                # Graceful shutdown drains admitted attempts. Project-command
                # process-group signalling belongs to the next P8 issue.
                if worker is not None:
                    while worker.children:
                        failed = worker.reap(draining=True) or failed
                        if worker.children:
                            sleep(_POLL_SECONDS)
            finally:
                for sig, handler in previous.items():
                    signal.signal(sig, handler)
        if failed:
            raise RuntimeError("worker-task exited unsuccessfully")
