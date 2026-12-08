import difflib
import json
import sqlite3

import pytest

from backend import discovery
from backend.event_store import EventStore
from backend.policy import load_policy
from backend.provider import Patch, Proposal, ProviderResult, Review, Usage
from backend.tick import reduce_tick


@pytest.fixture
def live_policy():
    return load_policy().model_copy(update={
        "mode": "live",
        "project_allowlist": (discovery.PROJECT,),
    })


def patch_for(path, base, revised):
    diff = "".join(difflib.unified_diff(
        base.splitlines(keepends=True), revised.splitlines(keepends=True),
        fromfile=f"a/{path}", tofile=f"b/{path}",
    ))
    return Patch(diff, (path,))


class ScriptedGemini:
    def __init__(self, session):
        self.role = session.role

    def result(self, value):
        return ProviderResult(value, Usage(1, 1, 1, "unknown"), "test-model")

    def propose(self, agent, goal, *, timeout_seconds):
        assert self.role == "planner"
        assert discovery.GOAL in goal
        assert timeout_seconds > 0
        return self.result(Proposal("fixture", "fixture", ("Keep the change focused.",)))

    def implement(self, agent, task, base, feedback, *, criteria, timeout_seconds):
        assert self.role == "implementer"
        if task == discovery.BOUNDARY.key:
            revised = ("# boundary attempt\n" + base if feedback is None
                       else base.replace("age > 18", "age >= 18"))
            path = discovery.SOURCE_PATH
        else:
            revised = base.replace("\n]", ',\n  ["double", -2, -4],\n  ["double", 3, 6]\n]')
            path = discovery.CASES_PATH
        return self.result(patch_for(path, base, revised))

    def review(self, agent, task, candidate, *, criteria, timeout_seconds, allow_handoff=False):
        assert self.role == "reviewer"
        assert len(candidate.test_results) == 1
        # Even an approval cannot override the runner's failed checks.
        return self.result(Review("approved", "Reviewed."))


def events_for(db, correlation_id):
    with sqlite3.connect(db) as connection:
        return [(kind, task, json.loads(payload)) for kind, task, payload in connection.execute(
            "SELECT type, task_id, payload FROM events WHERE correlation_id = ? ORDER BY sequence",
            (correlation_id,),
        )]


def test_goal_discovers_repairs_and_keeps_git_evidence(tmp_path, live_policy, monkeypatch):
    monkeypatch.setattr(discovery, "GeminiAdapter", ScriptedGemini)
    db = tmp_path / "run.db"
    evidence = tmp_path / "evidence"
    store = EventStore(db, reduce_tick)
    result = discovery.run_discovery(store, live_policy, evidence)
    assert result["discovered"] == 2
    assert result["completed"] == ["adult-boundary", "double-coverage"]
    assert result["head_sha"] == discovery.git(evidence, "rev-parse", "main")

    events = events_for(db, result["correlation_id"])
    states = [(task, payload["to"]) for kind, task, payload in events if kind == "task.state.changed"]
    assert states == [
        ("adult-boundary", "RUNNING"), ("adult-boundary", "SUCCEEDED"),
        ("double-coverage", "RUNNING"), ("double-coverage", "SUCCEEDED"),
    ]
    boundary = [payload for kind, task, payload in events
                if kind == "verification.completed" and task == "adult-boundary"]
    assert [event["exit_code"] for event in boundary] == [1, 1, 0]
    for event in boundary:
        assert discovery.git(evidence, "cat-file", "-t", event["head_sha"]) == "commit"
    assert boundary[0]["head_sha"] == discovery.git(evidence, "rev-parse", "main~2")
    assert boundary[1]["head_sha"] == discovery.git(evidence, "rev-parse", "attempt/adult-boundary/1")
    assert boundary[2]["head_sha"] == discovery.git(evidence, "rev-parse", "main~1")
    pack = json.loads((evidence / "evidence.json").read_text())
    assert pack["summary"] == result
    assert {event["mode"] for event in pack["events"]} == {"live"}
    assert {event["correlation_id"] for event in pack["events"]} == {result["correlation_id"]}
    decisions = [event for event in pack["events"] if event["type"] == "integration.completed"]
    assert [event["payload"]["decision"] for event in decisions] == ["rejected", "approved", "approved"]
    by_id = {event["event_id"]: event for event in pack["events"]}
    for decision in decisions:
        verification, review = [by_id[ref] for ref in decision["payload"]["evidence_refs"]]
        assert review["payload"]["input_fields"] == ["candidate", "criteria"]
        assert verification["payload"]["head_sha"] == review["payload"]["head_sha"] == decision["payload"]["head_sha"]
    checkpoints = [event["sequence"] for event in pack["events"] if event["type"] == "run.checkpointed"]
    assert len(checkpoints) == 2
    assert checkpoints == result["checkpoint_sequences"]
    snapshot = store.rebuild(discovery.PROJECT)
    assert snapshot.sequence == checkpoints[-1]
    assert snapshot.state["live_tick"]["head_sha"] == result["head_sha"]
    assert snapshot == store.rebuild(discovery.PROJECT, from_checkpoint=False)

    _, cases = discovery.read_candidate(evidence)
    assert ("double", -2, -4) in cases


def test_exhausted_rework_does_not_advance_main(tmp_path, live_policy, monkeypatch):
    monkeypatch.setattr(discovery, "GeminiAdapter", ScriptedGemini)
    db = tmp_path / "run.db"
    evidence = tmp_path / "evidence"
    policy = live_policy.model_copy(update={"max_rework_attempts": 0})
    result = discovery.run_discovery(EventStore(db, reduce_tick), policy, evidence)
    assert result["completed"] == []
    assert discovery.git(evidence, "rev-list", "--count", "main") == "1"
    assert discovery.git(evidence, "rev-list", "--count", "attempt/adult-boundary/1") == "2"
    events = events_for(db, result["correlation_id"])
    assert events[-2][2]["to"] == "BLOCKED"
    assert events[-1][0] == "run.checkpointed"
    assert events[-1][2]["state"] == "BLOCKED"


def test_patch_cannot_change_other_files_or_add_untrusted_code():
    baseline = discovery.read_candidate(discovery.ROOT)
    source = baseline[0]
    finding = discovery.BOUNDARY
    allowed = patch_for(finding.path, source, source.replace("age > 18", "age >= 18"))
    extra = patch_for("elsewhere.py", "x = 1\n", "x = 2\n")
    with pytest.raises(ValueError, match="unexpected patch paths"):
        discovery.apply_candidate(baseline, Patch(allowed.diff + extra.diff, allowed.changed_files), finding)
    with pytest.raises(KeyError):
        discovery.apply_candidate(baseline, patch_for(finding.path, source, "import os\n" + source), finding)


def test_reviewer_recommendation_changes_the_next_implementation_agent(tmp_path, live_policy, monkeypatch):
    class RecommendingGemini(ScriptedGemini):
        def __init__(self, session):
            self.role = session.assigned_role or session.role

        def review(self, agent, task, candidate, *, criteria, timeout_seconds, allow_handoff=False):
            if candidate.test_results[0].exit_code:
                assert allow_handoff
                return self.result(Review("changes_requested", "Repair the boundary.", recommend_planner=True))
            return super().review(agent, task, candidate, criteria=criteria, timeout_seconds=timeout_seconds)

    monkeypatch.setattr(discovery, "GeminiAdapter", RecommendingGemini)
    store = EventStore(tmp_path / "run.db", reduce_tick)
    discovery.run_discovery(store, live_policy, tmp_path / "evidence")
    events = store.read(discovery.PROJECT)
    handoff = next(event for event in events if event.type == "agent.role.changed")
    followup = next(event for event in events if event.sequence > handoff.sequence)
    assert followup.payload["operation"] == "implement"
    assert followup.agent_id == handoff.payload["to_agent_id"] == "live-planner"
    assert followup.run_id == handoff.run_id
