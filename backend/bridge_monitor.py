"""Operator-side job for the isolated P11 discovery queue."""

import argparse
import json
import re
import sqlite3
import sys
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field

from backend.file_lock import exclusive
from backend.bridge_adapter import (
    BridgeError,
    BridgeProvider,
    PatchValue,
    ProposalValue,
    ReviewValue,
    StrictModel,
    atomic_write,
    read_result,
    validate_patch,
    validate_result,
)
from backend.discovery import BOUNDARY, COVERAGE, GOAL, PROJECT, Finding
from backend.events import EventDraft
from backend.read_repository import ReadRepository

ACTIVITY_LEASE = timedelta(seconds=30)
OPERATIONS = {"propose": "claude-bridge", "implement": "codex-bridge", "review": "claude-bridge"}
RESULT_VALUES = {"propose": ProposalValue, "implement": PatchValue, "review": ReviewValue}
FINDINGS = {finding.key: finding for finding in (BOUNDARY, COVERAGE)}


class Request(StrictModel):
    request_id: UUID
    idempotency_key: str = Field(pattern=r"^[a-f0-9]{64}$")
    operation: Literal["propose", "implement", "review"]
    agent_id: str
    provider: BridgeProvider
    payload: dict
    created_at: AwareDatetime
    deadline_at: AwareDatetime


class Activity(StrictModel):
    provider: BridgeProvider
    event_id: str
    state: Literal["waiting", "running"]


def queue_path(database: Path, queue: Path | None) -> Path:
    return (queue or database.expanduser().resolve().parent / "bridge").expanduser()


def load_request(path: Path) -> Request:
    raw, _ = read_result(path)
    request = Request.model_validate_json(raw)
    if path.name != f"{request.request_id}.json":
        raise BridgeError("file name does not match request")
    return request


def fixture_finding(request: Request, evidence: dict) -> Finding:
    """Require the trusted discovery operation and its exact fixture scope."""
    payload = request.payload
    finding = FINDINGS.get(evidence["task_id"])
    metadata = evidence["payload"]
    if (
        finding is None
        or metadata.get("bridge_request_key") != request.idempotency_key
        or metadata.get("provider") != request.provider
        or metadata.get("operation") != request.operation
        or evidence["agent_id"] != request.agent_id
        or OPERATIONS.get(request.operation) != request.provider
    ):
        raise BridgeError("request is outside the fixture allowlist")
    if request.operation == "propose":
        if payload != {"goal": f"{GOAL} {finding.criterion}"}:
            raise BridgeError("invalid proposal goal")
        return finding
    if (
        payload.get("criteria") != [finding.criterion]
        or not isinstance(payload.get("task_id"), str)
        or not re.fullmatch(f"{finding.key}:[a-f0-9]{{64}}", payload["task_id"])
    ):
        raise BridgeError("request is outside the fixture allowlist")
    if request.operation == "implement":
        base = payload.get("base")
        if (
            set(payload) != {"task_id", "base", "criteria", "allowed_paths", "feedback"}
            or payload["allowed_paths"] != [finding.path]
            or payload["feedback"] not in (None, "Revise the patch to meet the fixture criteria.")
            or not isinstance(base, str)
            or not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", base)
            or base != metadata.get("base_sha")
        ):
            raise BridgeError("invalid implementation scope")
    else:
        if set(payload) != {"task_id", "diff", "criteria"} or not isinstance(payload["diff"], str):
            raise BridgeError("invalid review input")
        if payload["diff"]:
            validate_patch(PatchValue(diff=payload["diff"], changed_files=[finding.path]), (finding.path,))
    return finding


def live_evidence(repository: ReadRepository) -> dict[str, dict]:
    with repository.store._transaction() as db:
        project = db.execute("SELECT state FROM projects WHERE project_id = ?", (PROJECT,)).fetchone()
        if project is None or project["state"] != "RUNNING":
            return {}
        # Only each agent's latest tool event can still be in flight.
        rows = db.execute("""
            SELECT event_id, agent_id, task_id, payload FROM (
                SELECT event_id, agent_id, task_id, payload, type, mode, source,
                       row_number() OVER (PARTITION BY agent_id ORDER BY sequence DESC) AS rank
                FROM events WHERE project_id = ? AND type IN ('tool.started', 'tool.completed')
            ) WHERE rank = 1 AND type = 'tool.started' AND source = 'discovery' AND mode = 'live'
            """, (PROJECT,))
        return {row["agent_id"]: {**dict(row), "payload": json.loads(row["payload"])} for row in rows}


class Monitor:
    def __init__(self, database: Path, queue: Path | None = None) -> None:
        self.repository = ReadRepository(database.expanduser())
        self.queue = queue_path(database, queue)

    def files(self, directory: str):
        return sorted((self.queue / directory).glob("*.json"))

    def activity_file(self, request: Request) -> Path:
        return self.queue / "claimed" / f".active-{request.request_id}"

    def result_exists(self, path: Path) -> bool:
        return any(candidate.exists() for candidate in (
            self.queue / "results" / path.name, self.queue / "done" / f"result-{path.name}",
        ))

    @contextmanager
    def locked(self):
        # All monitor mutations use this lock. The adapter still owns its own
        # identity/acceptance records and never takes the monitor lock.
        with (self.queue / "done" / ".monitor.lock").open("ab") as lock:
            exclusive(lock, blocking=True)
            yield

    def activity(self) -> dict[str, Activity]:
        if not (self.queue / "requests").is_dir():
            return {}
        evidence = live_evidence(self.repository)
        states = {}
        for directory in ("requests", "claimed"):
            for path in self.files(directory):
                try:
                    request = load_request(path)
                    now = datetime.now(UTC)
                    if (request.deadline_at <= now or self.result_exists(path)
                            or request.agent_id not in evidence):
                        continue
                    event = evidence[request.agent_id]
                    self.authorized_finding(request, event)
                    running = False
                    if directory == "claimed":
                        try:
                            raw, _ = read_result(self.activity_file(request))
                            expires = datetime.fromisoformat(raw.decode("ascii"))
                            running = now < expires <= now + ACTIVITY_LEASE
                        except (OSError, ValueError, BridgeError, TypeError):
                            pass
                    states[request.agent_id] = Activity(
                        provider=request.provider, event_id=event["event_id"],
                        state="running" if running else "waiting",
                    )
                except (OSError, ValueError, BridgeError):
                    continue
        return states

    def authorized_finding(self, request: Request, event: dict) -> Finding:
        finding = fixture_finding(request, event)
        manifest = self.queue / "done" / f".request-{request.idempotency_key}.json"
        raw, _ = read_result(manifest)
        if Request.model_validate_json(raw) != request:
            raise BridgeError("request does not match its adapter record")
        return finding

    def scan(self) -> dict:
        if not (self.queue / "done").is_dir():
            return {}
        with self.locked():
            outstanding = False
            for directory in ("requests", "claimed"):
                for path in self.files(directory):
                    try:
                        request = load_request(path)
                        if (self.queue / "done" / f"result-{path.name}").exists():
                            archive = f"completed-{directory}-{path.name}"
                        elif request.deadline_at <= datetime.now(UTC):
                            archive = f"expired-{directory}-{path.name}"
                        else:
                            outstanding |= directory == "claimed"
                            continue
                        path.rename(self.queue / "done" / archive)
                        self.activity_file(request).unlink(missing_ok=True)
                    except (OSError, ValueError, BridgeError):
                        continue
            if outstanding:
                return {}
            for path in self.files("requests"):
                try:
                    request = load_request(path)
                    event = live_evidence(self.repository).get(request.agent_id)
                    if event is None:
                        continue
                    self.authorized_finding(request, event)
                    claimed = self.queue / "claimed" / path.name
                    if (request.deadline_at <= datetime.now(UTC) or claimed.exists()
                            or self.result_exists(path)):
                        continue
                    if live_evidence(self.repository).get(request.agent_id) != event:
                        continue
                    path.rename(claimed)
                    return {"request_id": str(request.request_id)}
                except (OSError, ValueError, BridgeError):
                    # A missing source after rename contention belongs to the winner.
                    continue
        return {}

    def operate(self, action: str, request_id: UUID, result_file: Path | None) -> dict:
        path = self.queue / "claimed" / f"{request_id}.json"
        with self.locked():
            request = load_request(path)
            marker = self.activity_file(request)
            if action == "idle":
                marker.unlink(missing_ok=True)
                return {}
            event = live_evidence(self.repository).get(request.agent_id)
            if event is None or self.result_exists(path) or request.deadline_at <= datetime.now(UTC):
                raise BridgeError("request is no longer live")
            finding = self.authorized_finding(request, event)
            if action == "input":
                if request.operation == "review":
                    return {name: request.payload[name] for name in ("diff", "criteria")}
                return request.payload
            if action == "active":
                expires = datetime.now(UTC) + ACTIVITY_LEASE
                atomic_write(marker, expires.isoformat().encode("ascii"))
                return {}
            if result_file is None:
                raise ValueError("finish requires a result file")
            raw, _ = read_result(result_file)
            result = validate_result(
                raw, request.model_dump(mode="json"),
                RESULT_VALUES[request.operation], (finding.path,),
            )
            if not result.session_ref or not result.session_ref.strip():
                raise BridgeError("actual session reference is required")
            EventDraft.validate_payload({"session_ref": result.session_ref, "model": result.model})
            if isinstance(result.value, ProposalValue):
                EventDraft.validate_payload(result.value.model_dump(mode="json"))
            if isinstance(result.value, ReviewValue):
                EventDraft.validate_payload({"summary": result.value.summary})
            if isinstance(result.value, PatchValue):
                for line in result.value.diff.splitlines():
                    EventDraft.validate_payload({"diff": line})
            if not result.completed_at <= datetime.now(UTC) < request.deadline_at:
                raise BridgeError("invalid completion time or expired request")
            if live_evidence(self.repository).get(request.agent_id) != event:
                raise BridgeError("request is no longer live")
            marker.unlink(missing_ok=True)
            atomic_write(self.queue / "results" / path.name, result.transport_bytes())
        return {}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--bridge-dir", type=Path)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("scan")
    for action in ("input", "active", "idle", "finish"):
        command = commands.add_parser(action)
        command.add_argument("request_id", type=UUID)
        if action == "finish":
            command.add_argument("result_file", type=Path)
    args = parser.parse_args()
    monitor = Monitor(args.db, args.bridge_dir)
    try:
        result = (monitor.scan() if args.action == "scan" else
                  monitor.operate(args.action, args.request_id, getattr(args, "result_file", None)))
    except (OSError, ValueError, BridgeError, sqlite3.Error):
        print("Bridge monitor operation failed.", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
