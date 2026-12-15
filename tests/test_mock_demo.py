import json
import subprocess
import sys

import pytest

from backend.demo import IMPLEMENTER, PLANNER, PROJECT, REVIEWER, ROOT, SOURCE_PATH, seed_demo, verify
from backend.event_store import EventStore
from backend.events import EventType
from backend.mock_adapter import BUG_TASK, COVERAGE_TASK, MockAdapter
from backend.policy import PolicyDenied, load_policy
from backend.demo_types import DemoCandidate, Example
from backend.provider import ProviderTimeout
from backend.state_machine import TaskState
from backend.tick import reduce_tick, tick


def test_mock_is_deterministic_and_reports_usage():
    adapter = MockAdapter()
    base = (ROOT / SOURCE_PATH).read_text()
    proposal = adapter.propose(PLANNER, "bug", timeout_seconds=1)
    assert proposal == adapter.propose(PLANNER, "bug", timeout_seconds=1)
    assert proposal.value.task_id == BUG_TASK
    initial = adapter.implement(IMPLEMENTER, BUG_TASK, base, None, timeout_seconds=1)
    assert initial == adapter.implement(IMPLEMENTER, BUG_TASK, base, None, timeout_seconds=1)
    assert verify(BUG_TASK, initial.value)
    first_review = adapter.review(REVIEWER, BUG_TASK, initial.value, timeout_seconds=1)
    assert first_review == adapter.review(REVIEWER, BUG_TASK, initial.value, timeout_seconds=1)
    assert first_review.value.verdict == "changes_requested"
    repaired = adapter.implement(IMPLEMENTER, BUG_TASK, base, first_review.value, timeout_seconds=1)
    assert repaired != initial
    assert verify(BUG_TASK, repaired.value)
    second_review = adapter.review(REVIEWER, BUG_TASK, repaired.value, timeout_seconds=1)
    assert second_review.value.verdict == "approved"
    for result in (proposal, initial, first_review, repaired, second_review):
        assert (result.usage.calls, result.usage.input_tokens, result.usage.output_tokens,
                result.usage.cost_usd) == (1, 0, 0, 0.0)


@pytest.mark.parametrize("operation,args", [
    ("propose", (PLANNER, "coverage")),
    ("implement", (IMPLEMENTER, COVERAGE_TASK, "", None)),
    ("review", (REVIEWER, COVERAGE_TASK, DemoCandidate("", ()))),
])
def test_mock_rejects_expired_timeout(operation, args):
    with pytest.raises(ProviderTimeout):
        getattr(MockAdapter(), operation)(*args, timeout_seconds=0)


def test_verifier_checks_source_and_examples_independently():
    base = (ROOT / SOURCE_PATH).read_text()
    assert not verify(BUG_TASK, DemoCandidate(base, (Example("is_adult", 18, True),)))
    assert not verify(COVERAGE_TASK, DemoCandidate(base, (Example("double", 3, 5),)))
    assert not verify(COVERAGE_TASK, DemoCandidate(base + "\nraise RuntimeError\n", (Example("double", 3, 6),)))


@pytest.mark.parametrize("scenario,rework_limit,verdicts,terminal", [
    ("coverage", 3, ["approved"], TaskState.SUCCEEDED),
    ("bug", 1, ["changes_requested", "approved"], TaskState.SUCCEEDED),
    ("bug", 0, ["changes_requested"], TaskState.BLOCKED),
])
def test_seeded_tick_lifecycle(tmp_path, scenario, rework_limit, verdicts, terminal):
    path = tmp_path / "demo.sqlite"
    policy_path = tmp_path / "policy.toml"
    policy_path.write_text(
        (ROOT / "backend/policy.toml").read_text().replace(
            "max_rework_attempts = 3", f"max_rework_attempts = {rework_limit}",
        ),
    )

    def cli(command, *args):
        result = subprocess.run(
            [sys.executable, "-m", "backend", command, "--db", str(path),
             "--policy", str(policy_path), *args],
            capture_output=True, text=True, timeout=10,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        payload = json.loads(result.stdout)
        assert payload["mode"] == "demo"
        return payload

    seed = cli("seed-demo", "--scenario", scenario)
    task_id = seed["task_id"]
    assert cli("seed-demo", "--scenario", scenario) == seed
    summary = cli("tick", "--project", PROJECT, "--agent", IMPLEMENTER)
    store = EventStore(path, reduce_tick)
    events = store.read(PROJECT)
    assert {event.mode for event in events} == {"demo"}
    assert [event.agent_id for event in events if event.type == EventType.AGENT_CREATED] == [
        PLANNER, IMPLEMENTER, REVIEWER,
    ]
    proposals = [event for event in events if event.type == EventType.TASK_PROPOSED]
    assert [event.task_id for event in proposals] == [task_id]
    proposal_calls = [event for event in events if event.type == EventType.TOOL_COMPLETED
                      and event.payload["operation"] == "propose"]
    assert [event.agent_id for event in proposal_calls] == [PLANNER]
    reviews = [event for event in events if event.type == EventType.TASK_REVIEW_COMPLETED]
    checks = [event for event in events if event.type == EventType.VERIFICATION_COMPLETED]
    implementation = [event for event in events if event.type == EventType.TOOL_COMPLETED
                      and event.payload["operation"] == "implement"]
    assert [event.payload["verdict"] for event in reviews] == verdicts
    assert checks and all(check.payload["level"] == "L0" for check in checks)
    assert len(implementation) == len(checks) == len(reviews)
    assert len({event.payload["head_digest"] for event in reviews}) == len(verdicts)
    for index, (change, check, review) in enumerate(zip(implementation, checks, reviews, strict=True)):
        assert change.agent_id == (IMPLEMENTER if index == 0 else PLANNER)
        assert review.agent_id == REVIEWER
        assert change.payload["head_digest"] == check.payload["head_digest"] == review.payload["head_digest"]
        assert check.payload["passed"] is True
        assert proposals[0].sequence < change.sequence < check.sequence < review.sequence

    handoff = [event for event in events if event.source == "role_assignment"]
    if len(verdicts) == 2:
        assert [event.type for event in handoff] == [
            EventType.DISCUSSION_STARTED, EventType.MESSAGE_RECORDED,
            EventType.DECISION_MADE, EventType.AGENT_ROLE_CHANGED,
        ]
        discussion, recommendation, decision, change = handoff
        assert all(event.task_id == task_id and event.run_id == reviews[0].run_id for event in handoff)
        assert recommendation.agent_id == REVIEWER
        assert recommendation.payload["intent"] == "PROPOSE_ROLE"
        assert decision.payload["decision"] == "handoff"
        assert change.agent_id == change.payload["to_agent_id"] == PLANNER
        assert change.payload["from_agent_id"] == IMPLEMENTER
        assert change.payload["evidence_refs"] == [checks[0].event_id, reviews[0].event_id]
        claims = [event for event in events if event.type == EventType.TASK_CLAIMED]
        assert [event.agent_id for event in claims] == [IMPLEMENTER, PLANNER]
        released = next(event for event in events if event.type == EventType.TASK_STATE_CHANGED
                        and event.payload["to"] == TaskState.RETRY_WAIT)
        assert (proposals[0].sequence < reviews[0].sequence < released.sequence
                < discussion.sequence < change.sequence < claims[1].sequence < implementation[1].sequence)
    else:
        assert not handoff

    integrations = [event for event in events if event.type == EventType.INTEGRATION_COMPLETED]
    states = [event.payload["to"] for event in events if event.type == EventType.TASK_STATE_CHANGED]
    if terminal == TaskState.SUCCEEDED:
        assert len(integrations) == 1
        assert integrations[0].payload["decision"] == "approved"
        assert integrations[0].payload["head_digest"] == reviews[-1].payload["head_digest"]
        assert reviews[-1].sequence < integrations[0].sequence < summary["checkpoint_sequence"]
    else:
        assert not integrations
        decision = next(event for event in events if event.type == EventType.DECISION_MADE)
        assert decision.payload["reason"] == "rework_limit"

    assert states.count(TaskState.RETRY_WAIT) == len(verdicts) - 1
    assert states[-1] == terminal
    assert summary["processed"] == 1
    snapshot = store.rebuild(PROJECT)
    assert snapshot.sequence == events[-1].sequence == summary["checkpoint_sequence"]
    assert snapshot.state["tick"]["phases"].count("REWORK") == verdicts.count("changes_requested")
    with store._transaction() as db:
        assert db.execute("SELECT state, lease, attempts FROM tasks").fetchone()[:] == (
            terminal, None, len(verdicts),
        )
    assert cli("tick", "--project", PROJECT, "--agent", IMPLEMENTER)["processed"] == 0


def test_demo_respects_provider_budget_and_fixture_policy(tmp_path):
    store = EventStore(tmp_path / "limits.sqlite", reduce_tick)
    policy = load_policy()
    seed_demo(store, policy, "bug")
    budget = policy.model_copy(update={"max_provider_calls_per_tick": 1})
    assert tick(store, PROJECT, IMPLEMENTER, budget).reason == "budget_limit"
    denied = policy.model_copy(update={"path_allowlist": ()})
    with pytest.raises(PolicyDenied):
        tick(store, PROJECT, IMPLEMENTER, denied)
    assert not any(event.type == EventType.TASK_CLAIMED for event in store.read(PROJECT))


def test_tick_blocks_after_spending_one_rework(tmp_path, monkeypatch):
    from backend.mock_adapter import MOCK_USAGE
    from backend.provider import ProviderResult, Review

    def request_changes(self, agent_id, task_id, candidate, *, timeout_seconds):
        return ProviderResult(Review("changes_requested", "Persistent review finding"), MOCK_USAGE)

    monkeypatch.setattr(MockAdapter, "review", request_changes)
    store = EventStore(tmp_path / "rework.sqlite", reduce_tick)
    policy = load_policy().model_copy(update={"max_rework_attempts": 1, "max_provider_calls_per_tick": 4})
    seed_demo(store, policy, "bug")
    tick(store, PROJECT, IMPLEMENTER, policy)

    events = store.read(PROJECT)
    assert [event.payload["verdict"] for event in events if event.type == EventType.TASK_REVIEW_COMPLETED] == [
        "changes_requested", "changes_requested",
    ]
    assert not any(event.type == EventType.INTEGRATION_COMPLETED for event in events)
    assert [event.payload["provider_calls_reserved"] for event in events if event.type == EventType.BUDGET_UPDATED] == [
        1, 4,
    ]
    with store._transaction() as db:
        assert db.execute("SELECT state, lease, attempts FROM tasks").fetchone()[:] == (
            TaskState.BLOCKED, None, 2,
        )


def test_failed_verification_triggers_volunteer_handoff(tmp_path, monkeypatch):
    def verify_rework(task_id, candidate):
        return any(example.argument == 18 for example in candidate.examples)

    monkeypatch.setattr("backend.tick.verify", verify_rework)
    store = EventStore(tmp_path / "verification.sqlite", reduce_tick)
    policy = load_policy()
    seed_demo(store, policy, "bug")
    tick(store, PROJECT, IMPLEMENTER, policy)

    events = store.read(PROJECT)
    failed = next(event for event in events if event.type == EventType.VERIFICATION_COMPLETED)
    volunteer = next(event for event in events if event.type == EventType.MESSAGE_RECORDED)
    change = next(event for event in events if event.type == EventType.AGENT_ROLE_CHANGED)
    first_review = next(event for event in events if event.type == EventType.TASK_REVIEW_COMPLETED)
    assert failed.payload["passed"] is False
    assert volunteer.agent_id == change.agent_id == PLANNER
    assert volunteer.payload["intent"] == "VOLUNTEER"
    assert change.payload["evidence_refs"] == [failed.event_id]
    assert failed.sequence < volunteer.sequence < change.sequence < first_review.sequence
    assert first_review.payload["verdict"] == "approved"
