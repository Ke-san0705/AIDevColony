"""File-backed provider for the isolated discovery fixture."""

import json
import math
import os
import re
import stat
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic, sleep
from typing import Literal
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from backend.file_lock import exclusive, open_regular
from backend.provider import (
    Patch,
    Proposal,
    ProviderResult,
    ProviderTimeout,
    Review,
    Usage,
)
from backend.provider_registry import BRIDGE_PROVIDERS

BridgeProvider = Literal["codex-bridge", "claude-bridge"]
MAX_DIFF_BYTES = 16_384
MAX_RESULT_BYTES = 128 * 1024


def bridge_key(operation: str, task_id: str, attempt: int) -> str:
    return sha256(json.dumps([operation, task_id, attempt]).encode()).hexdigest()


class BridgeError(RuntimeError):
    """The bridge returned an unusable response."""


class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class BridgeUsage(BaseModel, strict=True, extra="ignore"):
    calls: int = Field(default=1, ge=1, le=1)
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    cost: Literal["unknown"] = "unknown"


class ProposalValue(StrictModel):
    task_id: str = Field(min_length=1)
    dedupe_key: str = Field(min_length=1)
    criteria: list[str]


class PatchValue(StrictModel):
    diff: str = Field(min_length=1, max_length=MAX_DIFF_BYTES)
    changed_files: list[str] = Field(min_length=1)


class ReviewValue(StrictModel):
    verdict: Literal["approved", "changes_requested"]
    summary: str
    recommend_planner: bool = False


class BridgeResult(BaseModel, strict=True, extra="ignore"):
    request_id: UUID
    idempotency_key: str
    status: Literal["ok", "error"]
    value: ProposalValue | PatchValue | ReviewValue | None
    provider: BridgeProvider | Literal["claude-code-cli", "codex-cli"]
    model: str | None = Field(default=None, min_length=1)
    session_ref: str | None = Field(default=None, min_length=1)
    completed_at: AwareDatetime
    usage: BridgeUsage = Field(default_factory=BridgeUsage)

    def transport_bytes(self) -> bytes:
        # Forward only validated fields, never opaque extensions from the sender.
        data = self.model_dump(mode="json", exclude_unset=True)
        data["completed_at"] = self.completed_at.isoformat()
        return json.dumps(data, ensure_ascii=False).encode()


def atomic_write(path: Path, data: bytes) -> None:
    temporary = NamedTemporaryFile(dir=path.parent, prefix=".bridge-", delete=False)
    staged = Path(temporary.name)
    try:
        with temporary:
            temporary.write(data)
            temporary.flush()
            os.fsync(temporary.fileno())
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def read_result(path: Path) -> tuple[bytes, float]:
    # Opening nonblocking also prevents a FIFO or symlink from stalling a poll.
    with os.fdopen(open_regular(path), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_RESULT_BYTES:
            raise BridgeError("invalid bridge result file")
        return stream.read(MAX_RESULT_BYTES + 1), info.st_mtime


_HUNK = re.compile(r"@@ -[0-9]{1,10}(?:,([0-9]{1,10}))? \+[0-9]{1,10}(?:,([0-9]{1,10}))? @@(?: .*)?")


def validate_patch(value: PatchValue, allowed_paths: tuple[str, ...]) -> None:
    # Accept in-place text edits in git unified format. Count hunk lines so
    # file markers embedded in source text are interpreted as hunk contents.
    if len(value.diff.encode()) > MAX_DIFF_BYTES:
        raise BridgeError("bridge diff exceeds size limit")
    lines = value.diff.replace("\r\n", "\n").rstrip("\n").split("\n")
    index = 0
    paths = []
    while index < len(lines):
        git_header = lines[index].startswith("diff --git ")
        path = next((path for path in allowed_paths if lines[index] == (
            f"diff --git a/{path} b/{path}" if git_header else f"--- a/{path}"
        )), None)
        if path is None or path in paths:
            raise BridgeError("bridge diff contains an unauthorized file")
        paths.append(path)
        index += git_header
        if git_header and index < len(lines) and re.fullmatch(
            r"index [0-9a-f]+\.\.[0-9a-f]+(?: 100(?:644|755))?", lines[index],
        ):
            index += 1
        if lines[index:index + 2] != [f"--- a/{path}", f"+++ b/{path}"]:
            raise BridgeError("bridge diff contains invalid file markers")
        index += 2
        start = index
        while index < len(lines) and (hunk := _HUNK.fullmatch(lines[index])):
            old, new = (int(count) if count is not None else 1 for count in hunk.groups())
            index += 1
            while index < len(lines) and (old or new):
                prefix = lines[index][:1]
                if lines[index] != r"\ No newline at end of file":
                    if prefix not in (" ", "-", "+"):
                        break
                    old -= prefix != "+"
                    new -= prefix != "-"
                    if old < 0 or new < 0:
                        break
                index += 1
            if old or new:
                raise BridgeError("bridge diff has an invalid hunk")
            if index < len(lines) and lines[index] == r"\ No newline at end of file":
                index += 1
        if index == start:
            raise BridgeError("bridge diff has no text edits")
    if paths != value.changed_files:
        raise BridgeError("bridge diff does not match changed_files")


def validate_result(
    raw: bytes, request: dict, expected: type[ProposalValue | PatchValue | ReviewValue],
    allowed_paths: tuple[str, ...],
) -> BridgeResult:
    try:
        if len(raw) > MAX_RESULT_BYTES:
            raise BridgeError("bridge result exceeds size limit")
        result = BridgeResult.model_validate_json(raw)
    except ValidationError:
        raise BridgeError("invalid bridge result schema") from None
    if (
        str(result.request_id) != request["request_id"]
        or result.idempotency_key != request["idempotency_key"]
        or result.provider != request["provider"]
        or (result.session_ref is not None and not result.session_ref.strip())
        or result.completed_at < datetime.fromisoformat(request["created_at"])
    ):
        raise BridgeError("bridge result metadata does not match the request")
    if result.status == "ok":
        if not isinstance(result.value, expected):
            raise BridgeError("unexpected bridge result value")
        if isinstance(result.value, PatchValue):
            validate_patch(result.value, allowed_paths)
    elif result.value is not None:
        raise BridgeError("bridge error value must be null")
    return result


class StructuredAdapter:
    """Shared request payloads and strict result conversion."""

    @staticmethod
    def _result(result, value):
        return ProviderResult(
            value, Usage(**result.usage.model_dump(exclude={"cost"}), cost_usd=result.usage.cost),
            result.model, result.provider, result.session_ref,
        )

    def propose(self, agent_id: str, goal: str, *, timeout_seconds: float,
                task_id: str | None = None, attempt: int = 1) -> ProviderResult[Proposal]:
        result = self._call("propose", agent_id, task_id or sha256(goal.encode()).hexdigest(),
                            attempt, {"goal": goal}, ProposalValue, timeout_seconds)
        value = result.value
        return self._result(result, Proposal(value.task_id, value.dedupe_key, tuple(value.criteria)))

    def implement(self, agent_id: str, task_id: str, base: str, feedback: Review | None, *,
                  timeout_seconds: float, criteria: tuple[str, ...] = (),
                  attempt: int = 1) -> ProviderResult[Patch]:
        if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", base):
            raise BridgeError("bridge base must be a fixture commit reference")
        payload = {
            "task_id": task_id, "base": base, "criteria": list(criteria),
            "feedback": feedback.summary if feedback is not None else None,
            "allowed_paths": list(self.allowed_paths),
        }
        result = self._call("implement", agent_id, task_id, attempt, payload, PatchValue, timeout_seconds)
        return self._result(result, Patch(result.value.diff, tuple(result.value.changed_files)))

    def review(self, agent_id: str, task_id: str, candidate: Patch, *, timeout_seconds: float,
               criteria: tuple[str, ...] = (), attempt: int = 1) -> ProviderResult[Review]:
        # The trusted runner can normalize a submitted edit to an empty
        # candidate diff. It still goes through review and verification.
        if candidate.diff:
            validate_patch(PatchValue(diff=candidate.diff, changed_files=list(candidate.changed_files)),
                           self.allowed_paths)
        payload = {"task_id": task_id, "diff": candidate.diff, "criteria": list(criteria)}
        result = self._call("review", agent_id, task_id, attempt, payload, ReviewValue, timeout_seconds)
        return self._result(result, Review(**result.value.model_dump()))


class BridgeAdapter(StructuredAdapter):
    def __init__(
        self, queue: Path, provider: BridgeProvider, *, allowed_paths: tuple[str, ...],
        poll_seconds: float = 0.1,
    ) -> None:
        if provider not in BRIDGE_PROVIDERS or not math.isfinite(poll_seconds) or poll_seconds <= 0:
            raise ValueError("invalid bridge adapter configuration")
        self.queue = queue.expanduser()
        self.provider = provider
        self.allowed_paths = allowed_paths
        self.poll_seconds = poll_seconds
        for directory in ("requests", "claimed", "results", "done"):
            (self.queue / directory).mkdir(mode=0o700, parents=True, exist_ok=True)

    @contextmanager
    def _locked(self, end: float):
        with (self.queue / "done" / ".adapter.lock").open("ab") as lock:
            while True:
                if monotonic() >= end:
                    raise ProviderTimeout("bridge call deadline reached")
                try:
                    exclusive(lock)
                    break
                except BlockingIOError:
                    sleep(min(self.poll_seconds, max(0, end - monotonic())))
            yield

    def _request(self, operation, agent_id, task_id, attempt, payload, now, deadline):
        key = bridge_key(operation, task_id, attempt)
        record = self.queue / "done" / f".request-{key}.json"
        pending = self.queue / "done" / f".pending-{key}.json"
        # Keep the request identity after the runner moves or archives its
        # copy. The pending record covers interruption before publication.
        if record.exists():
            data = json.loads(record.read_bytes())
        else:
            data = {
                "request_id": str(uuid4()), "idempotency_key": key,
                "operation": operation, "agent_id": agent_id, "provider": self.provider,
                "payload": payload, "created_at": now.isoformat(), "deadline_at": deadline.isoformat(),
            }
            encoded = json.dumps(data).encode()
            atomic_write(pending, encoded)
            atomic_write(record, encoded)
        if data["provider"] != self.provider or data["agent_id"] != agent_id or data["payload"] != payload:
            raise BridgeError("bridge request conflicts with an existing attempt")
        if pending.exists() and datetime.now(UTC) < datetime.fromisoformat(data["deadline_at"]):
            os.replace(pending, self.queue / "requests" / f'{data["request_id"]}.json')
        return data

    def _call(self, operation, agent_id, task_id, attempt, payload, expected, timeout_seconds):
        if not math.isfinite(timeout_seconds):
            raise ValueError("bridge timeout must be finite")
        if timeout_seconds <= 0:
            raise ProviderTimeout("bridge call deadline reached")
        end = monotonic() + timeout_seconds
        now = datetime.now(UTC)
        with self._locked(end):
            request = self._request(
                operation, agent_id, task_id, attempt, payload, now,
                now + timedelta(seconds=timeout_seconds),
            )
        deadline = datetime.fromisoformat(request["deadline_at"])
        name = f'{request["request_id"]}.json'
        result_path = self.queue / "results" / name
        accepted_path = self.queue / "done" / f"result-{name}"
        while True:
            with self._locked(end):
                try:
                    raw, _ = read_result(accepted_path)
                    modified = 0
                except FileNotFoundError:
                    if datetime.now(UTC) >= deadline:
                        raise ProviderTimeout("bridge request deadline reached") from None
                    try:
                        raw, modified = read_result(result_path)
                    except FileNotFoundError:
                        raw = None
                    except OSError:
                        raise BridgeError("invalid bridge result file") from None
                if raw is not None:
                    result = validate_result(raw, request, expected, self.allowed_paths)
                    if max(result.completed_at.timestamp(), modified) >= deadline.timestamp():
                        raise ProviderTimeout("bridge result arrived after the deadline")
                    if not accepted_path.exists():
                        if datetime.now(UTC) >= deadline or monotonic() >= end:
                            raise ProviderTimeout("bridge call deadline reached")
                        atomic_write(accepted_path, result.transport_bytes())
                    break
            delay = min(self.poll_seconds, end - monotonic(), (deadline - datetime.now(UTC)).total_seconds())
            sleep(max(0, delay))
        if result.status == "error":
            raise BridgeError("bridge execution failed")
        return result
