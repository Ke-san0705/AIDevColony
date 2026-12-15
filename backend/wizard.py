"""Desktop-only practice review. No checkout, integration or arbitrary prompts."""
import logging
import os
import subprocess
import sys
from contextlib import contextmanager
from datetime import UTC, datetime
from difflib import unified_diff
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict

from backend.bridge_adapter import PatchValue, validate_patch
from backend.cli_adapter import CLI, CODEX, DESKTOP_FLAGS, ApiKeyError, CliAdapter, CliError, CodexCliAdapter
from backend.demo import BRANCH, IMPLEMENTER, PROJECT, REPOSITORY, SOURCE_PATH, record
from backend.discovery import (
    BASELINE_CASES, SOURCES, integration_allowed, read_candidate, write_fixture,
)
from backend.event_store import EventStore
from backend.events import EventDraft, EventType
from backend.execution_control import BudgetExceeded, ExecutionControl, ExecutionStopped
from backend.fixture_checks import failed_cases
from backend.isolation_runner import BLOCKED, verify_fixture
from backend.mock_adapter import BUG_TASK, MockAdapter
from backend.policy import Operation, load_policy
from backend.provider import Patch, ProviderTimeout
from backend.provider_registry import CLI_PROVIDERS, REGISTRY
from backend.state_machine import OrganizationState
from backend.tick import reduce_tick


def check_example(index: int) -> bool:
    # Neither the candidate file nor any provider output is executed.
    return not failed_cases(SOURCES[index], BASELINE_CASES)


def verify_example(root: Path, source: str) -> bool:
    index = str(SOURCES.index(source))
    if getattr(sys, "frozen", False):
        command = [sys.executable, "--check-example", index]
    else:
        command = [sys.executable, "-I", "-B", "-c",
                   "import sys; sys.path.insert(0, sys.argv[1]); "
                   "from backend.wizard import check_example; "
                   "sys.exit(not check_example(int(sys.argv[2])))",
                   str(Path(__file__).resolve().parents[1]), index]
    env = {key: os.environ[key] for key in ("SYSTEMROOT", "TEMP", "TMP") if key in os.environ}
    result = subprocess.run(command, cwd=root, env=env, timeout=15, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return result.returncode == 0


def verify_practice(root: Path, source: str) -> tuple[str | None, str, bool]:
    # Only this fixed exercise may run outside the container. Never retry a
    # failed test, timeout or malformed verifier report at a weaker level.
    report, failures = verify_fixture((source, BASELINE_CASES), 5, require_coverage=False)
    if BLOCKED not in failures:
        return "L2", "rootless_docker_confirmed", report.exit_code == 0
    reason = failures[1]
    if reason not in {
        "isolation_unavailable_on_platform", "docker_cli_missing", "docker_not_rootless",
        "rootless_docker_unavailable", "container_launch_failed", "container_verifier_unavailable",
    }:
        return None, reason, False
    try:
        return "L1", reason, verify_example(root, source)
    except (OSError, subprocess.TimeoutExpired):
        return "L1", reason, False


class Assignment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reviewer: Literal["codex-cli", "claude-code-cli"]


class DesktopCodex(CodexCliAdapter):
    # The packaged demo has no .git directory.
    flags = DESKTOP_FLAGS


ADAPTERS = {CODEX: DesktopCodex, CLI: CliAdapter}
logger = logging.getLogger(__name__)


def reason(error):
    if isinstance(error, ApiKeyError):
        return "key"
    return {
        "cli_missing": "missing", "cli_not_logged_in": "logout",
        "cli_api_key": "key", "cli_subscription_required": "unconfirmed",
        "cli_limit": "limit", "cli_status_failed": "unconfirmed",
    }.get(str(error), "failed")


def inspect(provider):
    descriptor = REGISTRY[provider]
    if descriptor.state == "removed":
        return dict(provider=provider, version=None, status="removed")
    adapter = ADAPTERS[provider](allowed_paths=(SOURCE_PATH,))
    try:
        version = adapter.version()
    except (CliError, ProviderTimeout):
        version = None
    try:
        adapter.detect(10)
        status = "ready"
    except (CliError, ProviderTimeout) as error:
        status = reason(error)
        logger.warning("%s auth_status=%s", provider, status)
    return dict(provider=provider, version=version, status=status)


def detect_reviewers():
    for provider in CLI_PROVIDERS:
        descriptor = REGISTRY[provider]
        if "review" not in descriptor.operations or descriptor.auth != "subscription":
            continue
        result = inspect(provider)
        warning = descriptor.notice()
        if result["status"] not in ("missing", "removed") and not descriptor.verified_version(result["version"]):
            warning = f"未確認バージョンです。{warning}"
        if warning:
            logger.warning("%s %s", provider, warning)
        yield dict(**result, name=descriptor.name, login=descriptor.login, warning=warning,
                   state=descriptor.state, successor=descriptor.successor)


class Wizard:
    def __init__(self, database: Path):
        self.store = EventStore(database, reduce_tick)
        self.path = database.parent / "settings" / "wizard.json"
        self.lock = Lock()

    def saved(self):
        try:
            return Assignment.model_validate_json(self.path.read_bytes()).reviewer
        except (OSError, ValueError):
            return None

    def settings(self):
        provider = self.saved()
        result = {"reviewer": provider}
        if provider and (notice := REGISTRY[provider].notice()):
            logger.warning("%s", notice)
            result["warning"] = notice
        return result

    @contextmanager
    def running(self):
        with self.store._transaction() as db:
            state = db.execute("SELECT state FROM projects WHERE project_id=?", (PROJECT,)).fetchone()
            if not state or state[0] != OrganizationState.RUNNING:
                raise ExecutionStopped()
        yield

    def run(self, assignment: Assignment):
        if not self.lock.acquire(blocking=False):
            return {"status": "busy"}
        try:
            descriptor = REGISTRY[assignment.reviewer]
            if descriptor.state == "removed":
                logger.warning("%s", descriptor.notice())
                return {"status": "removed", "warning": descriptor.notice()}
            if "review" not in descriptor.operations or descriptor.auth != "subscription":
                return {"status": "unconfirmed"}
            adapter = ADAPTERS[assignment.reviewer](allowed_paths=(SOURCE_PATH,), guard=self.running)
            adapter.detect(10)
            self.path.parent.mkdir(exist_ok=True)
            pending = self.path.with_suffix(".tmp")
            pending.write_text(assignment.model_dump_json(), encoding="utf-8")
            pending.replace(self.path)
            control = ExecutionControl(self.store, PROJECT, load_policy())
            run = str(uuid4())
            reservation = control.reserve(run, Operation(REPOSITORY, BRANCH, "provider_call"),
                                          provider_calls=1)
            try:
                return {"status": self.practice(adapter, run)}
            finally:
                control.release(reservation.reservation_id)
        except (CliError, ProviderTimeout) as error:
            logger.warning("%s practice=%s", assignment.reviewer, reason(error))
            return {"status": reason(error)}
        except ExecutionStopped:
            return {"status": "stopped"}
        except BudgetExceeded:
            return {"status": "budget"}
        except Exception:
            # Never serialize provider exceptions or raw process output.
            return {"status": "failed"}
        finally:
            self.lock.release()

    def practice(self, adapter, run):
        task = f"practice-{run}"
        agent = adapter.provider
        context = dict(task_id=task, run_id=run, correlation_id=run)
        base = SOURCES[0]
        record(self.store, PROJECT, EventType.TOOL_STARTED, {"operation": "implement"},
               agent_id=IMPLEMENTER, source="mock_adapter", **context)
        candidate = MockAdapter().implement(
            IMPLEMENTER, BUG_TASK, base, None,
            timeout_seconds=5,
        ).value
        record(self.store, PROJECT, EventType.TOOL_COMPLETED, {"operation": "implement"},
               agent_id=IMPLEMENTER, source="mock_adapter", **context)
        diff = "".join(unified_diff(base.splitlines(True), candidate.source.splitlines(True),
                                    "a/" + SOURCE_PATH, "b/" + SOURCE_PATH))
        validate_patch(PatchValue(diff=diff, changed_files=[SOURCE_PATH]), (SOURCE_PATH,))
        with TemporaryDirectory() as directory:
            root = Path(directory)
            write_fixture(root, candidate.source, BASELINE_CASES)
            # Only canonical source from the trusted AST table reaches failed_cases.
            source, cases = read_candidate(root)
            if cases != BASELINE_CASES:
                raise ValueError("unexpected practice cases")
            level, selection_reason, passed = verify_practice(root, source)
        evidence = dict(base_sha=sha256(base.encode()).hexdigest(),
                        head_sha=sha256(source.encode()).hexdigest(), attempt=1)
        verification = record(self.store, PROJECT, EventType.VERIFICATION_COMPLETED,
                              dict(**evidence, passed=passed, test_sha=evidence["head_sha"], level=level,
                                   reason=selection_reason), **context)
        if not passed:
            return "failed"

        def emit(kind, **payload):
            return self.store.append(EventDraft(
                schema_version=1, event_id=str(uuid4()), timestamp=datetime.now(UTC),
                project_id=PROJECT, mode="live", source="desktop_review", type=kind,
                agent_id=agent, payload=dict(provider=agent, **payload), **context,
            ))

        started = False

        def start_review():
            nonlocal started
            emit(EventType.AGENT_ROLE_CHANGED, role="review")
            emit(EventType.AGENT_STATUS_CHANGED, status="working")
            started = True
            emit(EventType.TOOL_STARTED, operation="review")

        adapter.on_execute = start_review
        try:
            result = adapter.review(agent, task, Patch(diff, (SOURCE_PATH,)),
                                    criteria=("Age 18 and above must count as adult.",),
                                    timeout_seconds=120)
            emit(EventType.TOOL_COMPLETED, operation="review")
            if not result.session_ref or result.session_ref == "demo":
                return "failed"
            # Keep the CLI's session ID and free-form response out of events.
            session = sha256(result.session_ref.encode()).hexdigest()
            review = emit(EventType.TASK_REVIEW_COMPLETED, **evidence,
                          session_ref=session, verdict=result.value.verdict)
            accepted = integration_allowed(
                verification, review, run_id=run, task_id=task, **evidence,
                bundled_practice=True, implementer_session="demo", reviewer_session=session,
            )
            if result.value.verdict == "changes_requested":
                return "rejected"
            return "approved" if accepted else "failed"
        finally:
            if started:
                emit(EventType.AGENT_STATUS_CHANGED, status="idle")
