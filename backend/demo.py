"""Trusted seed, audit, and verification for the local mock repository."""

import ast
import json
import sqlite3
from dataclasses import asdict
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from pydantic import JsonValue

from backend.coordinator import Coordinator
from backend.demo_types import DemoCandidate
from backend.event_store import EventStore
from backend.events import Event, EventDraft, EventType
from backend.execution_control import ExecutionControl
from backend.mock_adapter import BUG_TASK, DEMO_MODE, DEMO_TASKS, MockAdapter
from backend.policy import Operation, PolicyConfig, PolicyDenied
from backend.provider import Usage
from backend.state_machine import OrganizationState

PROJECT = "local-demo"
REPOSITORY = "local/demo"
BRANCH = "main"
PLANNER = "demo-planner"
IMPLEMENTER = "demo-implementer"
REVIEWER = "demo-reviewer"
AGENTS = ((PLANNER, "propose"), (IMPLEMENTER, "implement"), (REVIEWER, "review"))
ROOT = Path(__file__).resolve().parents[1]
SOURCE_PATH = "fixtures/demo-repo/eligibility.py"

# Independently maintained expectations. Candidate code is never imported or executed.
_EXPECTED = """\
def double(value: int) -> int:
    return value * 2

def is_adult(age: int) -> bool:
    return age >= 18
"""


def record(
    store: EventStore, project_id: str, event_type: EventType, payload: dict[str, JsonValue],
    *, source: str = "demo", task_id: str | None = None, agent_id: str | None = None,
    run_id: str | None = None, correlation_id: str | None = None,
) -> Event:
    return store.append(EventDraft(
        schema_version=1, event_id=str(uuid4()), timestamp=datetime.now(UTC),
        project_id=project_id, type=event_type, mode=DEMO_MODE, source=source,
        task_id=task_id, agent_id=agent_id, run_id=run_id, correlation_id=correlation_id,
        payload=payload,
    ))


def usage_payload(usage: Usage) -> dict[str, JsonValue]:
    # Report counts without relaxing the event store's sensitive-key filter.
    return {
        "calls": usage.calls,
        "input": {"token_count": usage.input_tokens},
        "output": {"token_count": usage.output_tokens},
        "cost_usd": usage.cost_usd,
    }


def is_seeded_task(db: sqlite3.Connection, project_id: str, task_id: str) -> bool:
    if task_id not in DEMO_TASKS.values():
        return False
    return db.execute(
        """SELECT 1 FROM events
           WHERE project_id = ? AND task_id = ? AND mode = 'demo'
             AND type = ? AND source = 'mock_adapter'
             AND json_extract(payload, '$.operation') = 'propose'
           LIMIT 1""",
        (project_id, task_id, EventType.TOOL_COMPLETED),
    ).fetchone() is not None


def seed_demo(store: EventStore, policy: PolicyConfig, scenario: str) -> str:
    """Register the three logical mock agents and submit one proposed task."""
    task_id = DEMO_TASKS[scenario]
    operation = Operation(REPOSITORY, BRANCH, "provider_call")
    if policy.mode != DEMO_MODE:
        raise PolicyDenied("demo seed requires demo mode")
    policy.authorize(PROJECT, operation, root=None)
    coordinator = Coordinator(store, PROJECT)
    with store._atomic_write() as db:
        project = db.execute(
            "SELECT repo_ref, default_branch FROM projects WHERE project_id = ?", (PROJECT,),
        ).fetchone()
        if project is None:
            store.create_project(
                PROJECT, repo_ref=REPOSITORY, default_branch=BRANCH,
                goal="Local mock development loop", state=OrganizationState.RUNNING,
            )
        elif tuple(project) != (REPOSITORY, BRANCH):
            raise PolicyDenied("existing project does not match the demo repository")

        agents = db.execute(
            "SELECT agent_id, provider, model, active_roles FROM agents WHERE project_id = ?",
            (PROJECT,),
        ).fetchall()
        registered = {row["agent_id"]: tuple(row)[1:] for row in agents}
        if len(registered.keys() | dict(AGENTS).keys()) > policy.max_agents:
            raise PolicyDenied("demo seed exceeds the agent limit")
        for agent_id, role in AGENTS:
            role_json = json.dumps([role])
            existing = registered.get(agent_id)
            if existing is not None:
                if existing != ("mock", "demo", role_json):
                    raise PolicyDenied("demo agent ID is already in use")
                continue
            db.execute(
                """INSERT INTO agents
                   (project_id, agent_id, provider, model, capabilities, active_roles, status, session_ref)
                   VALUES (?, ?, 'mock', 'demo', ?, ?, 'idle', ?)""",
                (PROJECT, agent_id, role_json, role_json, f"demo:{agent_id}"),
            )
            record(store, PROJECT, EventType.AGENT_CREATED, {"role": role, "provider": "mock"},
                   agent_id=agent_id)

        existing = db.execute(
            """SELECT task_id FROM task_deduplication
               WHERE project_id = ? AND dedupe_key = ?""",
            (PROJECT, task_id),
        ).fetchone()
        if existing is not None:
            if existing["task_id"] != task_id or not is_seeded_task(db, PROJECT, task_id):
                raise PolicyDenied("demo dedupe key is already in use")
            return task_id

        control = ExecutionControl(store, PROJECT, policy)
        seed_id = str(uuid4())
        reservation = control.reserve(seed_id, operation, provider_calls=1)
        context = {"agent_id": PLANNER, "task_id": task_id, "source": "mock_adapter",
                   "run_id": reservation.reservation_id, "correlation_id": seed_id}
        record(store, PROJECT, EventType.TOOL_STARTED, {"operation": "propose"}, **context)
        adapter = MockAdapter()
        result = adapter.propose(
            PLANNER, scenario, timeout_seconds=(reservation.deadline - datetime.now(UTC)).total_seconds(),
        )
        proposal = result.value
        coordinator.propose_task(proposal.task_id, dedupe_key=proposal.dedupe_key, criteria=proposal.criteria)
        record(store, PROJECT, EventType.TOOL_COMPLETED,
               {"operation": "propose", "usage": usage_payload(result.usage)}, **context)
        control.release(reservation.reservation_id)
        return proposal.task_id


def read_fixture(policy: PolicyConfig, project_id: str, operation: Operation) -> str:
    if (project_id, operation.repository, operation.branch) != (PROJECT, REPOSITORY, BRANCH):
        raise PolicyDenied("mock fixture requires the local demo repository")
    policy.authorize(project_id, Operation(REPOSITORY, BRANCH, "read_file", (SOURCE_PATH,)), root=ROOT)
    return (ROOT / SOURCE_PATH).read_text(encoding="utf-8")


def verify(task_id: str, candidate: DemoCandidate) -> bool:
    """Check the permitted fixture implementation and evaluate proposed examples."""
    expected = _EXPECTED if task_id == BUG_TASK else _EXPECTED.replace("age >= 18", "age > 18")
    try:
        if ast.dump(ast.parse(candidate.source)) != ast.dump(ast.parse(expected)):
            return False
    except SyntaxError:
        return False

    for example in candidate.examples:
        if example.function == "double":
            actual = example.argument * 2
        elif example.function == "is_adult":
            actual = example.argument >= (18 if task_id == BUG_TASK else 19)
        else:
            return False
        if type(actual) is not type(example.expected) or actual != example.expected:
            return False
    return bool(candidate.examples)


def candidate_digest(candidate: DemoCandidate) -> str:
    body = json.dumps(asdict(candidate), sort_keys=True).encode()
    return sha256(body).hexdigest()
