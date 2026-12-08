import difflib
import json
import os
import sqlite3

import pytest

from backend import discovery
from backend.event_store import EventStore
from backend.policy import PolicyDenied, load_policy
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
    read_candidate = discovery.read_candidate
    worktrees = []

    def observe_candidate(root):
        if root != discovery.ROOT:
            assert (root / ".git").is_dir()
            assert discovery.git(root, "rev-parse", "--show-toplevel") == str(root)
            worktrees.append(root)
        return read_candidate(root)

    monkeypatch.setattr(discovery, "read_candidate", observe_candidate)
    result = discovery.run_discovery(store, live_policy, evidence)
    assert len(worktrees) == 3
    assert all(not root.exists() for root in worktrees)
    assert discovery.git(evidence, "worktree", "list", "--porcelain").count("worktree ") == 1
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


@pytest.fixture
def candidate_repo(tmp_path):
    discovery.git(tmp_path, "init", "--template=")
    discovery.write_fixture(tmp_path, *discovery.read_candidate(discovery.ROOT))
    discovery.git(tmp_path, "add", "--", *discovery.PATHS)
    return tmp_path


@pytest.mark.parametrize("outside", ["elsewhere.py", "../outside.py", ".git/config", "fixtures/demo-repo/.git/config"])
def test_patch_cannot_write_outside_authorized_paths(candidate_repo, live_policy, outside):
    path = discovery.SOURCE_PATH
    source = (candidate_repo / path).read_text()
    allowed = patch_for(path, source, source.replace("age > 18", "age >= 18"))
    extra = patch_for(outside, "x = 1\n", "x = 2\n")
    with pytest.raises(PolicyDenied):
        discovery.apply_candidate(
            candidate_repo, Patch(allowed.diff + extra.diff, allowed.changed_files),
            discovery.BOUNDARY, live_policy,
        )
    assert (candidate_repo / path).read_text() == source
    assert not (candidate_repo.parent / "outside.py").exists()


@pytest.mark.parametrize("link", ["symbolic", "hard"])
def test_candidate_rejects_linked_fixture_files(candidate_repo, live_policy, link):
    target = candidate_repo / discovery.SOURCE_PATH
    source = target.read_text()
    outside = candidate_repo.parent / "outside.py"
    outside.write_text(source)
    target.unlink()
    if link == "symbolic":
        target.symlink_to(outside)
    else:
        os.link(outside, target)
    patch = patch_for(discovery.SOURCE_PATH, source, source.replace("age > 18", "age >= 18"))
    with pytest.raises(PolicyDenied, match="links?"):
        discovery.apply_candidate(candidate_repo, patch, discovery.BOUNDARY, live_policy)
    assert outside.read_text() == source


def test_patch_cannot_add_untrusted_code(candidate_repo, live_policy):
    path = discovery.SOURCE_PATH
    source = (candidate_repo / path).read_text()
    with pytest.raises(KeyError):
        discovery.apply_candidate(
            candidate_repo, patch_for(path, source, "import os\n" + source),
            discovery.BOUNDARY, live_policy,
        )


def test_cleanup_failure_is_recorded_and_retried_at_next_tick(tmp_path, live_policy, monkeypatch):
    monkeypatch.setattr(discovery, "GeminiAdapter", ScriptedGemini)
    remove = discovery.shutil.rmtree
    attempts = []

    def fail_once(root):
        attempts.append(root)
        if len(attempts) == 1:
            raise OSError("simulated cleanup failure")
        remove(root)

    monkeypatch.setattr(discovery.shutil, "rmtree", fail_once)
    db = tmp_path / "run.db"
    result = discovery.run_discovery(EventStore(db, reduce_tick), live_policy, tmp_path / "evidence")
    events = events_for(db, result["correlation_id"])
    cleanup = [(task, payload) for kind, task, payload in events
               if kind == "tool.completed" and payload["operation"] == "worktree_cleanup"]
    assert cleanup == [("adult-boundary", {
        "operation": "worktree_cleanup", "status": "failed",
        "worktree_id": attempts[0].name, "recovery": False,
    })]
    assert attempts[0] == attempts[2]
    assert all(not root.exists() for root in attempts)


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
