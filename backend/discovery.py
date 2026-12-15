"""Goal-driven discovery and bounded repair of the local eligibility fixture."""

import ast
import json
import os
import shutil
import stat
import subprocess
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import mkdtemp
from time import monotonic, sleep
from typing import Literal
from uuid import uuid4

from backend.bridge_adapter import (
    BRIDGE_PROVIDERS, BridgeAdapter, BridgeError, BridgeProvider, StructuredAdapter, bridge_key,
)
from backend.cli_adapter import CLI_PROVIDERS, CODEX, CliAdapter, CliError, CodexCliAdapter
from backend.demo import PROJECT as DEMO_PROJECT
from backend.demo import BRANCH, REPOSITORY, ROOT, SOURCE_PATH, usage_payload
from backend.event_store import EventStore
from backend.events import Event, EventDraft, EventType, JsonValue
from backend.execution_control import BudgetExceeded, ExecutionControl, ExecutionStopped
from backend.file_lock import directory_lock_fd, exclusive
from backend.gemini_adapter import GEMINI_MODELS, GeminiAdapter, GeminiError, GeminiSession, review_input
from backend.isolation_runner import BLOCKED as ISOLATION_BLOCKED, verify_fixture
from backend.policy import Operation, PolicyConfig, PolicyDenied
from backend.user_settings import load_settings
from backend.provider_registry import REGISTRY, check_state
from backend.provider import Patch, ProviderTimeout, Review, TestReport
from backend.roles import record_handoff
from backend.state_machine import OrganizationState, TaskState

PROJECT = "local-discovery"
# This ref exists in the freshly initialized local evidence repository.
INTEGRATION_REF = "refs/heads/main"
GOAL = "Improve correctness and test coverage of the local eligibility module."
COMPARISON_SCENARIO = "comparison"
HYPOTHESES = (
    ("signed-inputs", "Use a negative and a positive integer for the double cases."),
    ("zero-and-nonzero", "Use zero and a nonzero integer for the double cases."),
)
AC03_SCENARIO = "ac03-handoff"
AC03_FIRST_ATTEMPT = (
    "For this first candidate, add exactly one correct double case for input -2, "
    "without adding any other cases or changing the existing is_adult cases. "
    "This is a partial submission for verification."
)
AC03_REVIEW = (
    "When the runner reports an exit code of 1 for the partial coverage candidate, "
    "request changes and recommend the planner take over and complete the coverage. "
    "Use the test result in your review summary."
)
CASES_PATH = "fixtures/demo-repo/cases.json"
PATHS = (SOURCE_PATH, CASES_PATH)
# Only these two reviewed ASTs can be evaluated by the trusted fixture tests.
SOURCE = """\
def double(value: int) -> int:
    return value * 2


def is_adult(age: int) -> bool:
    return age {comparison} 18
"""
SOURCES = tuple(SOURCE.format(comparison=op) for op in (">", ">="))
SOURCE_BY_AST = {ast.dump(ast.parse(source)): source for source in SOURCES}
BASELINE_CASES = [("is_adult", 17, False), ("is_adult", 18, True), ("is_adult", 19, True)]


@dataclass(frozen=True)
class Finding:
    key: str
    path: str
    evidence: str
    criterion: str


BOUNDARY = Finding("adult-boundary", SOURCE_PATH, "is_adult(18) failed its fixture test",
                   "Fix is_adult so it passes all existing cases, leaving double unchanged.")
COVERAGE = Finding("double-coverage", CASES_PATH, "double has no fixture test cases",
                   "Add at least two distinct integer inputs for double with correct expected results. "
                   "Preserve the existing is_adult cases and do not change Python source.")


def read_candidate(root: Path) -> tuple[str, list[tuple[str, int, int | bool]]]:
    source = SOURCE_BY_AST[ast.dump(ast.parse((root / SOURCE_PATH).read_text(encoding="utf-8")))]
    cases = json.loads((root / CASES_PATH).read_text(encoding="utf-8"))
    if not isinstance(cases, list) or len(cases) > 32:
        raise ValueError("invalid fixture cases")
    parsed = []
    for case in cases:
        if not isinstance(case, list) or len(case) != 3:
            raise ValueError("invalid fixture case")
        name, argument, expected = case
        expected_type = {"double": int, "is_adult": bool}.get(name) if isinstance(name, str) else None
        if type(argument) is not int or type(expected) is not expected_type:
            raise ValueError("invalid fixture case values")
        parsed.append((name, argument, expected))
    if not all(case in parsed for case in BASELINE_CASES):
        raise ValueError("existing cases must be preserved")
    return source, parsed


def verify_worktree(
    root: Path, snapshot: tuple[str, list], timeout: float, *, require_coverage: bool,
) -> tuple[TestReport, list[str]]:
    # Send the validated snapshot only. The checkout stays on the host.
    return verify_fixture(snapshot, timeout, require_coverage=require_coverage)


class IsolationBlocked(Exception):
    """The fixture verifier could not run inside its required boundary."""


def integration_allowed(
    verification: Event, review: Event, *, run_id: str, task_id: str,
    base_sha: str, head_sha: str, attempt: int, implementer_session: str, reviewer_session: str,
    bundled_practice: bool = False,
) -> bool:
    level = verification.payload.get("level")
    practice = (
        bundled_practice and task_id == f"practice-{run_id}"
        and verification.project_id == review.project_id == DEMO_PROJECT
    )
    return (
        (level == "L2" or (level == "L1" and practice))
        and verification.type == EventType.VERIFICATION_COMPLETED
        and verification.payload.get("passed") is True
        and verification.payload.get("test_sha") == head_sha
        and review.type == EventType.TASK_REVIEW_COMPLETED
        and review.payload.get("verdict") == "approved"
        and review.payload.get("session_ref") == reviewer_session
        and reviewer_session != implementer_session
        and all(
            event.run_id == run_id and event.task_id == task_id
            and event.payload.get("base_sha") == base_sha
            and event.payload.get("head_sha") == head_sha
            and event.payload.get("attempt") == attempt
            for event in (verification, review)
        )
    )


def git(root: Path, *args: str, input_text: str | None = None) -> str:
    env = {
        "PATH": os.defpath, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CEILING_DIRECTORIES": str(root.parent), "GIT_TERMINAL_PROMPT": "0",
        "GIT_AUTHOR_NAME": "ADC fixture runner", "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
        "GIT_COMMITTER_NAME": "ADC fixture runner", "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
    }
    executable = "git"
    if sys.platform == "win32":
        # Windows executable search can consult the current directory first.
        binary = next((Path(d) / "git.exe" for d in os.get_exec_path()
                       if Path(d).is_absolute() and (Path(d) / "git.exe").is_file()), None)
        if binary is None:
            raise FileNotFoundError("Git for Windows unavailable")
        executable = str(binary)
        env.update(SYSTEMROOT=os.environ["SYSTEMROOT"], PATH=str(binary.parent))
    # Binary stdin prevents Python from translating a validated LF patch back to CRLF.
    result = subprocess.run(
        [executable, "-c", "core.hooksPath=/dev/null", "-c", "core.autocrlf=false",
         "-c", "commit.gpgSign=false", *args],
        cwd=root, input=input_text.encode() if input_text is not None else None,
        capture_output=True, timeout=10, env=env,
    )
    if result.returncode:
        raise ValueError("fixture Git operation failed")
    return result.stdout.decode().strip()


def write_fixture(root: Path, source: str, cases: list[tuple[str, int, int | bool]]) -> None:
    (root / SOURCE_PATH).parent.mkdir(parents=True, exist_ok=True)
    (root / SOURCE_PATH).write_text(source, encoding="utf-8", newline="\n")
    lines = ",\n".join(f"  {json.dumps(case)}" for case in cases)
    (root / CASES_PATH).write_text(f"[\n{lines}\n]\n", encoding="utf-8", newline="\n")


@contextmanager
def candidate_directory(pool: Path, remaining: Callable[[], float]):
    # Reconciliation and active checkouts share this lock across processes.
    pool.mkdir(mode=0o700, exist_ok=True)
    fd = directory_lock_fd(pool)
    try:
        while True:
            remaining()
            try:
                exclusive(fd)
                break
            except BlockingIOError:
                sleep(min(0.05, remaining()))
        remaining()
        yield
    finally:
        os.close(fd)


def remove_candidate(root: Path, emit, *, recovery: bool) -> None:
    try:
        if sys.platform == "win32":
            # Git stores read-only objects. Retry only file deletion, never
            # chmod through a link or junction outside the candidate.
            def retry_delete(function, path, exc_info):
                if function not in (os.unlink, os.remove) or not stat.S_ISREG(os.lstat(path).st_mode):
                    raise exc_info[1]
                os.chmod(path, stat.S_IWRITE)
                function(path)

            shutil.rmtree(root, onerror=retry_delete)
        else:
            shutil.rmtree(root)
    except OSError:
        emit(EventType.TOOL_COMPLETED, {
            "operation": "worktree_cleanup", "status": "failed",
            "worktree_id": root.name, "recovery": recovery,
        })


def recover_candidates(pool: Path, emit, remaining: Callable[[], float]) -> None:
    with candidate_directory(pool, remaining):
        for root in sorted(pool.glob("candidate-*")):
            remove_candidate(root, emit, recovery=True)


@contextmanager
def candidate_worktree(
    pool: Path, evidence: Path, base_sha: str, emit, remaining: Callable[[], float],
):
    with candidate_directory(pool, remaining), isolated_checkout(pool, evidence, base_sha, emit) as root:
        yield root


@contextmanager
def isolated_checkout(pool: Path, evidence: Path, base_sha: str, emit):
    root = Path(mkdtemp(prefix="candidate-", dir=pool))
    try:
        # evidence is the Git repository initialized by run_discovery with
        # only canonical fixture data. Copy Git objects without hard links.
        git(root, "clone", "--local", "--no-hardlinks", "--no-checkout", "--", evidence.as_posix(), ".")
        git(root, "switch", "--detach", base_sha)
        yield root
    finally:
        remove_candidate(root, emit, recovery=False)


def apply_candidate(root: Path, patch: Patch, finding: Finding, policy: PolicyConfig) -> tuple[str, list]:
    if finding.path not in PATHS or patch.changed_files != (finding.path,) or len(patch.diff) > 16_384:
        raise ValueError("patch must change only the finding's authorized file")
    diff = patch.diff.replace("\r\n", "\n")
    stats = git(root, "apply", "--numstat", "-z", input_text=diff)
    paths = tuple(record.split("\t", 2)[-1] for record in stats.split("\0") if record)
    operation = Operation(REPOSITORY, BRANCH, "write_file", paths)
    policy.authorize(PROJECT, operation, root=root)
    if paths != (finding.path,):
        raise ValueError("unexpected patch paths")
    # The demo updates regular files in place. Reject structural changes even
    # when the path reported by numstat would otherwise be allowed.
    if git(root, "apply", "--summary", input_text=diff):
        raise ValueError("patch must preserve a regular fixture file")
    git(root, "apply", "--index", input_text=diff)
    policy.authorize(PROJECT, operation, root=root)
    if not (root / finding.path).is_file():
        raise ValueError("patch must preserve a regular fixture file")
    return read_candidate(root)


@dataclass(frozen=True)
class DiscoveryAdapters:
    """Explicit assignments for local fixture discovery."""

    planner: BridgeProvider | Literal["gemini"] = "gemini"
    implementer: BridgeProvider | Literal["gemini"] = "gemini"
    reviewer: BridgeProvider | Literal["gemini", "claude-code-cli", "codex-cli"] = "gemini"
    queue: Path | None = None

    def __post_init__(self):
        for role, operation in zip(("planner", "implementer", "reviewer"), ("propose", "implement", "review")):
            provider = getattr(self, role)
            if provider not in REGISTRY:
                raise ValueError("invalid provider assignment")
            descriptor = check_state(provider)
            if descriptor.kind == "mock" or operation not in descriptor.operations:
                raise ValueError("invalid provider assignment")
            if descriptor.kind == "cli" and descriptor.auth != "subscription":
                raise ValueError("invalid provider assignment")

    @classmethod
    def load(cls, path: Path | None, queue: Path | None, **overrides):
        if path is None:
            return cls._configured({}, queue, overrides)
        return load_settings(path, {"planner", "implementer", "reviewer"},
                             lambda config: cls._configured(config, queue, overrides))

    @classmethod
    def _configured(cls, config, queue, overrides):
        # An override must not silently mask a retired provider in the file.
        for provider in config.values():
            if isinstance(provider, str) and provider in REGISTRY and REGISTRY[provider].state == "removed":
                check_state(provider)
        config.update({key: value for key, value in overrides.items() if value is not None})
        for role, provider in config.items():
            if role not in ("planner", "implementer", "reviewer") or not isinstance(provider, str):
                raise ValueError("invalid provider assignment")
        return cls(queue=queue, **config)

    def create(self, database: Path, paths: tuple[str, ...]) -> dict[str, StructuredAdapter]:
        return {
            role: BridgeAdapter(self.queue or database.resolve().parent / "bridge", provider,
                                allowed_paths=paths)
            for role in ("planner", "implementer", "reviewer")
            if (provider := getattr(self, role)) in BRIDGE_PROVIDERS
        }

    @property
    def enabled(self) -> bool:
        return any(provider != "gemini" for provider in (self.planner, self.implementer, self.reviewer))


def run_discovery(
    store: EventStore, policy: PolicyConfig, evidence: Path, *, delivery_id: str | None = None,
    scenario: str = "default", adapters: DiscoveryAdapters = DiscoveryAdapters(),
) -> dict[str, JsonValue]:
    """Dispatch at most once per delivery in this database, including after interruption."""
    if delivery_id is None:
        delivery_id = str(uuid4())
    if not delivery_id.strip():
        raise ValueError("delivery ID must be nonblank")
    if policy.mode != "live" or policy.max_agents < (4 if scenario == COMPARISON_SCENARIO else 3):
        raise PolicyDenied("discovery requires live mode and sufficient agents")
    if scenario not in ("default", AC03_SCENARIO, COMPARISON_SCENARIO):
        raise ValueError("unknown discovery scenario")
    if adapters.enabled and scenario != "default":
        raise ValueError("bridge adapters require default fixture discovery")
    ac03 = scenario == AC03_SCENARIO
    comparison = scenario == COMPARISON_SCENARIO
    if ac03 and (policy.max_rework_attempts < 1 or
                 min(policy.max_provider_calls_per_tick, policy.max_daily_provider_calls)
                 < 5 * len(GEMINI_MODELS)):
        raise PolicyDenied("AC-03 requires capacity for a handoff and one rework")
    operation = Operation(REPOSITORY, BRANCH, "provider_call")
    policy.authorize(PROJECT, operation, root=ROOT)
    for tool in ("read_file", "write_file"):
        policy.authorize(PROJECT, Operation(REPOSITORY, BRANCH, tool, PATHS), root=ROOT)
    evidence = evidence.resolve()

    with store._atomic_write() as db:
        project = db.execute(
            "SELECT repo_ref, default_branch, goal FROM projects WHERE project_id = ?", (PROJECT,),
        ).fetchone()
        if project is None:
            store.create_project(PROJECT, repo_ref=REPOSITORY, default_branch=BRANCH,
                                 goal=GOAL, state=OrganizationState.RUNNING)
        elif (project["repo_ref"], project["default_branch"]) != (REPOSITORY, BRANCH):
            raise PolicyDenied("existing project does not match the discovery fixture")
        goal = GOAL if project is None else project["goal"]
        key = (PROJECT, delivery_id)
        delivery = db.execute(
            """SELECT evidence_path, result FROM discovery_deliveries
               WHERE project_id = ? AND delivery_id = ?""", key,
        ).fetchone()
        if delivery is not None:
            if delivery["evidence_path"] != str(evidence):
                raise ValueError("delivery ID already belongs to a different evidence path")
            if delivery["result"] is None:
                return {"mode": "live", "correlation_id": delivery_id, "status": "waiting",
                        "reason": "delivery_incomplete"}
            return json.loads(delivery["result"])
        if (ac03 or comparison) and (evidence.exists() or evidence.is_symlink()):
            raise ValueError("scenario requires a new evidence directory")
        db.execute(
            "INSERT INTO discovery_deliveries (project_id, delivery_id, evidence_path) VALUES (?, ?, ?)",
            (*key, str(evidence)),
        )

    try:
        result = _discover(store, policy, evidence, operation, goal, delivery_id,
                           ac03=ac03, comparison=comparison, adapters=adapters)
    except (BudgetExceeded, ExecutionStopped) as error:
        result = {"mode": "live", "correlation_id": delivery_id, "status": "waiting",
                  "reason": str(error)}
    except ProviderTimeout:
        result = {"mode": "live", "correlation_id": delivery_id, "status": "stopped",
                  "reason": "provider_or_tick_timeout"}
    except CliError as error:
        result = {"mode": "live", "correlation_id": delivery_id, "status": "stopped",
                  "reason": str(error)}
    except BridgeError:
        result = {"mode": "live", "correlation_id": delivery_id, "status": "stopped",
                  "reason": "bridge_result_rejected"}
    except GeminiError as error:
        if not ac03:
            raise
        result = {"mode": "live", "correlation_id": delivery_id, "status": "stopped",
                  "reason": str(error)}
    if ac03 or comparison:
        result["scenario"] = scenario
    if "status" not in result or (ac03 and (evidence / ".git").is_dir()):
        _write_evidence(store, evidence, result)
    with store._transaction(write=True) as db:
        db.execute(
            "UPDATE discovery_deliveries SET result = ? WHERE project_id = ? AND delivery_id = ?",
            (json.dumps(result), *key),
        )
    return result


def _initialize_evidence(
    evidence: Path, baseline: tuple[str, list[tuple[str, int, int | bool]]],
) -> str:
    evidence.mkdir(mode=0o700)
    git(evidence, "init", "--initial-branch=main", "--template=")
    write_fixture(evidence, *baseline)
    git(evidence, "add", "--", *PATHS)
    git(evidence, "commit", "-m", "Snapshot discovery fixture")
    base_sha = git(evidence, "rev-parse", "HEAD")
    git(evidence, "switch", "--detach", base_sha)
    return base_sha


@dataclass(frozen=True)
class Trial:
    attempt: int
    branch: str
    verification: Event | None
    review_event: Event | None
    review: Review | None
    metrics: dict[str, JsonValue]
    reason: str

    @property
    def evidence_refs(self) -> list[str]:
        return [event.event_id for event in (self.verification, self.review_event) if event is not None]


def record_comparison(emit, base_sha: str, trials: list[Trial], selected: Trial | None) -> None:
    """Record measurements and explain each candidate's disposition."""
    results = []
    for trial in trials:
        payload = {
            "attempt": trial.attempt, "branch": trial.branch, "base_sha": base_sha,
            "head_sha": trial.verification.payload.get("head_sha") if trial.verification else None,
            "metrics": trial.metrics, "evidence_refs": trial.evidence_refs,
        }
        completed = emit(EventType.EXPERIMENT_COMPLETED, {**payload, "status": trial.reason})
        reason = trial.reason
        if trial is selected:
            reason = "passed_both_gates_and_ranked_first"
        elif reason == "eligible" and selected is not None:
            for metric in ("distinct_double_inputs", "changed_lines", "elapsed_seconds"):
                if trial.metrics[metric] != selected.metrics[metric]:
                    reason = f"ranked_lower_on_{metric}"
                    break
            else:
                reason = "ranked_lower_on_attempt_order"
        results.append({
            "branch": trial.branch, "decision": "selected" if trial is selected else "rejected",
            "reason": reason, "evidence_refs": [completed.event_id, *trial.evidence_refs],
        })
    emit(EventType.DECISION_MADE, {
        "phase": "parallel_experiment", "decision": "selected" if selected else "no_eligible_candidate",
        "base_sha": base_sha, "selected_branch": selected.branch if selected else None,
        "ranking": ["more_distinct_double_inputs", "fewer_changed_lines", "lower_elapsed_seconds",
                    "earlier_attempt"],
        "candidates": results,
    })


def _discover(
    store: EventStore, policy: PolicyConfig, evidence: Path, operation: Operation,
    goal: str, correlation_id: str, *, ac03: bool, comparison: bool, adapters: DiscoveryAdapters,
) -> dict[str, JsonValue]:
    # Isolate coverage from the unrelated adult-boundary failure in the demo.
    baseline = (SOURCES[1], BASELINE_CASES) if ac03 or comparison else read_candidate(ROOT)
    base_sha = None
    findings = []
    # read_candidate normalizes the source to one of the reviewed versions.
    adult_threshold = 19 if baseline[0] == SOURCES[0] else 18
    if any((age >= adult_threshold) != expected
           for name, age, expected in baseline[1] if name == "is_adult"):
        findings.append(BOUNDARY)
    if not any(name == "double" for name, _, _ in baseline[1]):
        findings.append(COVERAGE)

    planner, implementer, reviewer = (GeminiSession.open(role) for role in ("planner", "implementer", "reviewer"))
    control = ExecutionControl(store, PROJECT, policy, checkout=ROOT)
    db_path = store.path.resolve()
    pool = db_path.with_name(f".{db_path.name}.discovery-worktrees")
    completed: list[str] = []
    checkpoint_sequences: list[int] = []
    model_count = len(GEMINI_MODELS)
    retries = min(policy.max_rework_attempts,
                  max(0, (policy.max_provider_calls_per_tick // model_count - 3) // 2))

    if ac03:
        retries = 1
    if comparison:
        retries = 0

    @contextmanager
    def running():
        # Serialize process launch with pause/stop, never the provider wait.
        with store._transaction(write=True) as db:
            state = db.execute("SELECT state FROM projects WHERE project_id = ?", (PROJECT,)).fetchone()
            interrupted = db.execute(
                """SELECT 1 FROM events WHERE project_id = ? AND sequence > ?
                   AND source = 'local_operator' AND type = 'system.paused' LIMIT 1""",
                (PROJECT, cursor),
            ).fetchone()
            if interrupted or not state or state["state"] != OrganizationState.RUNNING:
                raise ExecutionStopped("project is not running")
            yield

    for finding in findings:
        # Each finding has its own finite tick and reservation, sharing the daily budget.
        tick_id = f"discovery:{correlation_id}:{finding.key}"
        comparison_reservation = None
        with store._atomic_write() as db:
            cursor = db.execute("SELECT COALESCE(MAX(sequence), 0) FROM events WHERE project_id = ?",
                                (PROJECT,)).fetchone()[0]
            reservation = control.reserve(tick_id, operation, provider_calls=(3 + retries * 2) * model_count)
            if comparison:
                comparison_reservation = control.reserve(tick_id, operation, provider_calls=2 * model_count)
        run_id = reservation.reservation_id
        worker = implementer

        def remaining() -> float:
            seconds = (reservation.deadline - datetime.now(UTC)).total_seconds()
            if seconds <= 0:
                raise ProviderTimeout("discovery tick deadline reached")
            return seconds

        bridge_task = f"{finding.key}:{sha256(correlation_id.encode()).hexdigest()}"
        group_id = str(uuid4()) if comparison else None

        def emit(kind, payload, session=None) -> Event:
            if group_id is not None:
                payload = {"experiment_group_id": group_id, **payload}
            return store.append(EventDraft(
                schema_version=1, event_id=str(uuid4()), timestamp=datetime.now(UTC),
                type=kind, project_id=PROJECT, agent_id=session.agent_id if session else None,
                task_id=finding.key, run_id=run_id, correlation_id=correlation_id,
                mode="live", source="discovery", payload=payload,
            ))

        def call(session, name, *args, audit=None, attempt=1, **kwargs):
            role = {"propose": "planner", "implement": "implementer", "review": "reviewer"}[name]
            bridge = bridges.get(role)
            if bridge is None:
                result = getattr(GeminiAdapter(session), name)(
                    session.agent_id, *args, timeout_seconds=remaining(), **kwargs,
                )
                provider, session_ref = "gemini", session.session_ref
            else:
                # Only trusted fixture criteria enter the queue. Gemini output
                # and the implementer's internal context stay outside it.
                if name == "propose":
                    args = (f"{GOAL} {finding.criterion}",)
                    options = {"task_id": bridge_task}
                elif name == "implement":
                    feedback = args[2]
                    if feedback is not None:
                        feedback = Review("changes_requested", "Revise the patch to meet the fixture criteria.")
                    args = (bridge_task, base_sha, feedback)
                    options = {"criteria": (finding.criterion,)}
                else:
                    args = (bridge_task, args[1])
                    options = {"criteria": (finding.criterion,)}
                    fields = {"task_id": bridge_task, "diff": args[1].diff,
                              "criteria": [finding.criterion]}
                    audit = {
                        "input_fields": list(fields),
                        "input_sha256": sha256(json.dumps(
                            fields, ensure_ascii=False, sort_keys=True,
                        ).encode("utf-8")).hexdigest(),
                    }
                metadata = {
                    "operation": name, "provider": bridge.provider,
                    "bridge_request_key": bridge_key(name, bridge_task, attempt),
                }
                if name == "implement":
                    metadata["base_sha"] = base_sha
                emit(EventType.TOOL_STARTED, metadata, session)
                result = getattr(bridge, name)(
                    session.agent_id, *args, timeout_seconds=remaining(), attempt=attempt, **options,
                )
                provider, session_ref = result.provider, result.session_ref
            emit(EventType.TOOL_COMPLETED, {
                "operation": name, "provider": provider, "model": result.model,
                "session_ref": session_ref, "usage": usage_payload(result.usage),
                **(audit or {}),
            }, session)
            return result.value, session_ref, audit

        def verify(
            root: Path, attempt: int, *, stage: str = "candidate",
        ) -> tuple[Event, TestReport]:
            tested_sha = git(root, "rev-parse", "HEAD")
            if git(root, "status", "--porcelain"):
                raise ValueError("verification requires a clean fixture checkout")
            snapshot = read_candidate(root)
            report, failures = verify_worktree(
                root, snapshot, remaining(), require_coverage=finding == COVERAGE,
            )
            blocked = ISOLATION_BLOCKED in failures
            if not blocked and (
                git(root, "rev-parse", "HEAD") != tested_sha or git(root, "status", "--porcelain")
            ):
                report = TestReport(report.command, 125)
                failures = ["test_checkout_changed"]
            event = emit(EventType.VERIFICATION_COMPLETED, {
                "base_sha": base_sha, "head_sha": tested_sha, "test_sha": tested_sha,
                "attempt": attempt, "stage": stage, "passed": report.exit_code == 0,
                "exit_code": report.exit_code, "failures": failures,
                "test_report": {"command": list(report.command), "exit_code": report.exit_code},
                "level": None if blocked else "L2",
                "reason": failures[1] if blocked else "rootless_docker_confirmed",
            })
            if blocked:
                raise IsolationBlocked
            return event, report

        def rework(attempt: int) -> None:
            if attempt <= retries:
                emit(EventType.TASK_STATE_CHANGED, {
                    "to": TaskState.RETRY_WAIT, "phase": "REWORK",
                    "base_sha": base_sha, "attempt": attempt,
                }, worker)

        def checkpoint(outcome: TaskState) -> None:
            with store._atomic_write():
                emit(EventType.TASK_STATE_CHANGED, {"to": outcome, "head_sha": base_sha}, worker)
                emit(EventType.RUN_CHECKPOINTED, {
                    "state": outcome, "head_sha": base_sha, "rework_limit": retries,
                })
                snapshot = store.checkpoint(PROJECT)
                checkpoint_sequences.append(snapshot.sequence)

        try:
            bridges = adapters.create(db_path, (finding.path,))
            if adapters.reviewer in CLI_PROVIDERS:
                adapter = CodexCliAdapter if adapters.reviewer == CODEX else CliAdapter
                cli = adapter(allowed_paths=(finding.path,), guard=running)
                bridges["reviewer"] = cli
                if base_sha is None:
                    version, verified = None, False
                    status = "unavailable"
                    try:
                        try:
                            version = cli.version(remaining())
                        except (CliError, ProviderTimeout):
                            version = None
                        verified = REGISTRY[cli.provider].verified_version(version)
                        if not verified:
                            print(f"{cli.provider}: 未確認バージョン ({version or 'unknown'})", file=sys.stderr)
                        cli.detect(remaining())
                        status = "logged_in"
                    except CliError as error:
                        status = str(error)
                        if cli.provider == CODEX and status in ("cli_not_logged_in", "cli_api_key"):
                            print("Run codex login on your PC and sign in with ChatGPT. "
                                  "https://developers.openai.com/codex/auth/", file=sys.stderr)
                        elif cli.provider == CODEX:
                            print("Confirm ChatGPT login with codex login.", file=sys.stderr)
                        elif status in ("cli_not_logged_in", "cli_subscription_required", "cli_status_failed"):
                            print("Run claude auth login on your PC.", file=sys.stderr)
                        raise
                    finally:
                        print(f"{cli.provider}: {status}", file=sys.stderr)
                        emit(EventType.TOOL_COMPLETED, {
                            "operation": "auth_status", "provider": cli.provider, "status": status,
                            "version": version, "verified_version": verified,
                        }, reviewer)
            recover_candidates(pool, emit, remaining)
            if base_sha is None:
                base_sha = _initialize_evidence(evidence, baseline)
            emit(EventType.TASK_PROPOSED, {
                "goal_id": PROJECT, "dedupe_key": finding.key, "evidence_refs": [base_sha, finding.path],
                "expected_value": finding.evidence, "acceptance_criteria": [finding.criterion],
                "risk": "low", "estimated_cost": "unknown",
                "dependencies": [BOUNDARY.key] if finding == COVERAGE and BOUNDARY in findings else [],
            }, planner)
            emit(EventType.TASK_STATE_CHANGED, {"to": TaskState.RUNNING, "base_sha": base_sha}, worker)
            with candidate_worktree(pool, evidence, base_sha, emit, remaining) as root:
                verify(root, 0, stage="baseline")
            proposal, _, _ = call(planner, "propose",
                            f"{goal}\nObserved at {base_sha}: {finding.evidence}. "
                            f"Produce criteria for {finding.path}. {finding.criterion}")
            criteria = (finding.criterion, *proposal.criteria)
            outcome = TaskState.BLOCKED

            def evaluate(root, attempt, worker, implementation_criteria, feedback, can_handoff, ref):
                started = monotonic()
                patch, implementer_session, _ = call(
                    worker, "implement", finding.key, base_file, feedback, attempt=attempt,
                    criteria=(
                        *implementation_criteria, f"The base is the full contents of {finding.path}. "
                        f"Use that repository-relative path as the only changed file.",
                    ),
                )
                try:
                    candidate = apply_candidate(root, patch, finding, policy)
                except (ValueError, KeyError, SyntaxError):
                    verification = emit(EventType.VERIFICATION_COMPLETED, {
                        "base_sha": base_sha, "attempt": attempt, "passed": False,
                        "reason": "invalid_patch", "level": None,
                    })
                    return Trial(attempt, ref, verification, None, None, {}, "invalid_patch")

                remaining()
                write_fixture(root, *candidate)
                git(root, "add", "--", *PATHS)
                git(root, "commit", "--allow-empty", "-m", f"{finding.key} attempt {attempt}")
                head_sha = git(root, "rev-parse", "HEAD")
                git(evidence, "fetch", "--no-tags", "--no-write-fetch-head", "--", root.as_posix(),
                    f"{head_sha}:refs/heads/{ref}")
                test_started = monotonic()
                verification, report = verify(root, attempt)
                test_seconds = monotonic() - test_started
                diff = git(root, "diff", "--no-ext-diff", base_sha, head_sha, "--", finding.path)
                reviewed_patch = Patch(diff, (finding.path,), (report,))
                review_criteria = (*criteria, AC03_REVIEW) if ac03 and can_handoff else criteria
                review_fields = review_input(reviewed_patch, review_criteria)
                review_evidence = {
                    "input_fields": list(review_fields),
                    "input_sha256": sha256(json.dumps(
                        review_fields, ensure_ascii=False, sort_keys=True,
                    ).encode("utf-8")).hexdigest(),
                }
                try:
                    review, reviewer_session, review_evidence = call(
                        reviewer, "review", finding.key, reviewed_patch, criteria=review_criteria,
                        allow_handoff=can_handoff, audit=review_evidence, attempt=attempt,
                    )
                except (GeminiError, ProviderTimeout) as error:
                    if not comparison:
                        raise
                    return Trial(attempt, ref, verification, None, None, {}, type(error).__name__)
                review_event = emit(EventType.TASK_REVIEW_COMPLETED, {
                    "verdict": review.verdict, "base_sha": base_sha, "head_sha": head_sha,
                    "attempt": attempt, "session_ref": reviewer_session, **review_evidence,
                }, reviewer)
                eligible = (
                    implementer_session is not None and reviewer_session is not None
                    and integration_allowed(
                        verification, review_event, run_id=run_id, task_id=finding.key,
                        base_sha=base_sha, head_sha=head_sha, attempt=attempt,
                        implementer_session=implementer_session, reviewer_session=reviewer_session,
                    )
                )
                metrics = {
                    "elapsed_seconds": monotonic() - started,
                    "test_seconds": test_seconds,
                    "test_exit_code": report.exit_code,
                    "review_verdict": review.verdict,
                    "distinct_double_inputs": len({arg for name, arg, _ in candidate[1] if name == "double"}),
                    "changed_lines": sum(line.startswith(("+", "-")) for line in diff.splitlines()
                                         if not line.startswith(("+++", "---"))),
                }
                reason = ("eligible" if eligible else
                          "trusted_tests_failed" if report.exit_code else "independent_review_gate_failed")
                return Trial(attempt, ref, verification, review_event, review, metrics, reason)

            base_file = (evidence / finding.path).read_text(encoding="utf-8")

            def compare_candidate(root, index, hypothesis, instruction, session):
                ref = f"experiment/{group_id}/{hypothesis}"
                git(root, "switch", "-c", ref)
                try:
                    return evaluate(root, index, session, (*criteria, instruction), None, False, ref)
                except (GeminiError, ProviderTimeout) as error:
                    return Trial(index, ref, None, None, None, {}, type(error).__name__)

            selected = None
            if comparison:
                other_worker = GeminiSession.open("implementer")
                # Keep reconciliation out of the pool until all workers have finished.
                with candidate_directory(pool, remaining), ExitStack() as checkouts:
                    roots = [checkouts.enter_context(isolated_checkout(pool, evidence, base_sha, emit))
                             for _ in HYPOTHESES]
                    executor = checkouts.enter_context(ThreadPoolExecutor(max_workers=len(roots)))
                    futures = [
                        executor.submit(compare_candidate, root, index, *hypothesis, session)
                        for index, (root, hypothesis, session) in enumerate(
                            zip(roots, HYPOTHESES, (implementer, other_worker), strict=True), start=1,
                        )
                    ]
                    trials = [future.result() for future in futures]
                selected = min(
                    (trial for trial in trials if trial.reason == "eligible"),
                    key=lambda trial: (
                        -trial.metrics["distinct_double_inputs"], trial.metrics["changed_lines"],
                        trial.metrics["elapsed_seconds"], trial.attempt,
                    ),
                    default=None,
                )
                record_comparison(emit, base_sha, trials, selected)

            feedback = None
            for attempt in range(1, retries + 2):
                can_handoff = False
                if comparison:
                    if selected is None:
                        break
                    trial = selected
                    attempt = trial.attempt
                else:
                    if attempt > 1:
                        emit(EventType.TASK_STATE_CHANGED, {
                            "to": TaskState.RUNNING, "base_sha": base_sha, "attempt": attempt,
                        }, worker)
                    implementation_criteria = (AC03_FIRST_ATTEMPT,) if ac03 and attempt == 1 else criteria
                    can_handoff = (
                        not bridges and attempt <= retries and worker == implementer
                        and policy.max_discussion_rounds > 0
                    )
                    with candidate_worktree(pool, evidence, base_sha, emit, remaining) as root:
                        trial = evaluate(root, attempt, worker, implementation_criteria, feedback, can_handoff,
                                         f"attempt/{finding.key}/{attempt}")
                verification, review_event, review = trial.verification, trial.review_event, trial.review
                if review_event is None:
                    feedback = Review("changes_requested", "Patch did not produce a valid fixture. "
                                      "Use a unified diff against the supplied file and preserve its schema.")
                    rework(attempt)
                    continue
                head_sha = review_event.payload["head_sha"]
                passed = verification.payload["passed"]
                accepted = trial.reason == "eligible"
                decision = {
                    "decision": "rejected",
                    "base_sha": base_sha, "head_sha": head_sha, "attempt": attempt,
                    "evidence_refs": [verification.event_id, review_event.event_id],
                }
                feedback = review if passed else Review(
                    "changes_requested", "Trusted fixture verification failed. Satisfy the acceptance criteria.",
                )
                if accepted:
                    remaining()
                    git(evidence, "merge-base", "--is-ancestor", base_sha, head_sha)
                    # Compare-and-swap in both directions so a stale base or a
                    # concurrently advanced ref cannot be overwritten.
                    git(evidence, "update-ref", INTEGRATION_REF, head_sha, base_sha)
                    integrated = False
                    try:
                        git(evidence, "reset", "--hard", head_sha)
                        postcheck, _ = verify(evidence, attempt, stage="post_integration")
                        remaining()
                        accepted = (
                            postcheck.payload.get("level") == "L2"
                            and postcheck.payload["passed"] is True
                            and postcheck.payload["test_sha"] == head_sha
                        )
                        decision["post_integration_verification_id"] = postcheck.event_id
                        if accepted:
                            decision["decision"] = "approved"
                            emit(EventType.INTEGRATION_COMPLETED, decision)
                            integrated = True
                    finally:
                        if not integrated:
                            git(evidence, "update-ref", INTEGRATION_REF, base_sha, head_sha)
                            git(evidence, "reset", "--hard", base_sha)
                    if not accepted:
                        decision["rollback_sha"] = base_sha
                        feedback = Review(
                            "changes_requested", "Post-integration verification failed. "
                            "The demo branch was restored to the base. Satisfy the acceptance criteria.",
                        )
                if accepted:
                    outcome = TaskState.SUCCEEDED
                    completed.append(finding.key)
                    base_sha = head_sha
                    break
                emit(EventType.INTEGRATION_COMPLETED, decision)
                if (can_handoff and (not ac03 or "missing_double_coverage" in verification.payload["failures"])
                        and review.verdict == "changes_requested" and review.recommend_planner):
                    record_handoff(
                        store, (verification, review_event), previous=worker.agent_id,
                        successor=planner.agent_id, nominator=reviewer.agent_id,
                    )
                    worker = planner.reassign("implementer")
                rework(attempt)

            checkpoint(outcome)
        except IsolationBlocked:
            outcome = TaskState.BLOCKED
            checkpoint(outcome)
        except (ValueError, OSError, RuntimeError, subprocess.SubprocessError):
            emit(EventType.TASK_STATE_CHANGED, {"to": TaskState.FAILED, "base_sha": base_sha}, worker)
            raise
        finally:
            if comparison_reservation is not None:
                control.release(comparison_reservation.reservation_id)
            control.release(run_id)

        if outcome == TaskState.BLOCKED:
            break

    if base_sha is None:
        base_sha = _initialize_evidence(evidence, baseline)
    git(evidence, "switch", "main")
    return {
        "mode": "live", "correlation_id": correlation_id, "goal": goal,
        "completed": completed, "discovered": len(findings), "head_sha": base_sha,
        "checkpoint_sequences": checkpoint_sequences,
    }


def _write_evidence(store: EventStore, evidence: Path, summary: dict[str, JsonValue]) -> None:
    events = [
        event.model_dump(mode="json") for event in store.read(PROJECT)
        if event.mode == "live" and event.correlation_id == summary["correlation_id"]
    ]
    (evidence / "evidence.json").write_text(
        json.dumps({"summary": summary, "events": events}, indent=2) + "\n",
        encoding="utf-8",
    )
