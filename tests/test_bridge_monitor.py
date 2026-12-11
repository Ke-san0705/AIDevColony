import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.bridge_adapter import BridgeAdapter, BridgeError, atomic_write, bridge_key
from backend.bridge_monitor import Monitor
from backend.discovery import BOUNDARY, COVERAGE, GOAL, PROJECT
from backend.event_store import EventStore
from backend.events import EventDraft
from backend.tick import reduce_tick


@pytest.fixture
def bridge(tmp_path):
    db = tmp_path / "discovery.db"
    queue = tmp_path / "custom-bridge"
    store = EventStore(db, reduce_tick)
    store.create_project(PROJECT, repo_ref="local/fixture", goal="Fixture", default_branch="main", state="RUNNING")
    monitor = Monitor(db, queue)
    adapter = BridgeAdapter(queue, "codex-bridge", allowed_paths=(BOUNDARY.path,))

    def request(operation="implement", deadline=30, *, provider=None, payload_override=None):
        provider = provider or ("codex-bridge" if operation == "implement" else "claude-bridge")
        agent = {"implement": "worker", "review": "reviewer", "propose": "planner"}[operation]
        publisher = adapter if provider == "codex-bridge" else BridgeAdapter(
            queue, provider, allowed_paths=(BOUNDARY.path,),
        )
        now = datetime.now(UTC)
        task_id = f"{BOUNDARY.key}:{'a' * 64}"
        base = "b" * 40
        key = bridge_key(operation, task_id, 1)
        event_id = str(uuid4())
        store.append(EventDraft(
            schema_version=1, project_id=PROJECT, agent_id=agent, task_id=BOUNDARY.key,
            event_id=event_id, timestamp=now, type="tool.started", mode="live", source="discovery",
            payload={"operation": operation, "provider": provider, "base_sha": base,
                     "bridge_request_key": key},
        ))
        payload = {"task_id": task_id, "criteria": [BOUNDARY.criterion]}
        if operation == "implement":
            payload.update(base=base, feedback=None, allowed_paths=[BOUNDARY.path])
        elif operation == "propose":
            payload = {"goal": f"{GOAL} {BOUNDARY.criterion}"}
        else:
            payload.update(diff="")
        published = publisher._request(
            operation, agent, task_id, 1, payload if payload_override is None else payload_override,
            now, now + timedelta(seconds=deadline),
        )
        return published, event_id, publisher

    return db, store, monitor, request


def test_claim_waiting_actual_work_result_and_cleanup(bridge):
    db, _, monitor, publish = bridge
    request, event_id, adapter = publish()
    name = request["request_id"] + ".json"
    request_id = UUID(request["request_id"])
    path = f"/api/projects/{PROJECT}/bridge"

    with TestClient(create_app(db, monitor.queue)) as api:
        assert api.get(path).json() == {
            "worker": {"event_id": event_id, "provider": "codex-bridge", "state": "waiting"},
        }
        with ThreadPoolExecutor(2) as workers:
            claims = list(workers.map(lambda _: monitor.scan(), range(2)))
        assert claims.count({"request_id": str(request_id)}) == 1
        assert claims.count({}) == 1
        assert not (monitor.queue / "requests" / name).exists()
        assert api.get(path).json()["worker"]["state"] == "waiting"
        assert monitor.operate("input", request_id, None)["base"] == "b" * 40

        monitor.operate("active", request_id, None)
        assert api.get(path).json()["worker"]["state"] == "running"
        atomic_write(monitor.queue / "claimed" / f".active-{request_id}",
                     (datetime.now(UTC) - timedelta(seconds=1)).isoformat().encode())
        assert api.get(path).json()["worker"]["state"] == "waiting"
        monitor.operate("active", request_id, None)
        monitor.operate("idle", request_id, None)
        assert api.get(path).json()["worker"]["state"] == "waiting"

        result_file = db.parent / "result.json"
        result = {
            **{field: request[field] for field in ("request_id", "idempotency_key", "provider")},
            "completed_at": datetime.now(UTC).isoformat(),
            "session_ref": "codex-task-123", "status": "error", "value": None,
            "usage": {"calls": 1, "cost": "unknown", "input_tokens": None, "output_tokens": None},
        }
        result_file.write_text(json.dumps({**result, "provider": "claude-bridge"}))
        with pytest.raises(BridgeError, match="metadata"):
            monitor.operate("finish", request_id, result_file)
        result_file.write_text(json.dumps(result))
        monitor.operate("finish", request_id, result_file)
        assert api.get(path).json() == {}
        with pytest.raises(BridgeError, match="no longer live"):
            monitor.operate("finish", request_id, result_file)

        with pytest.raises(BridgeError, match="execution failed"):
            adapter.implement("worker", request["payload"]["task_id"], "b" * 40, None,
                              criteria=(BOUNDARY.criterion,), timeout_seconds=5)
        assert monitor.scan() == {}
        assert (monitor.queue / "done" / f"completed-claimed-{name}").exists()


@pytest.mark.parametrize("state", ["STOPPED", "PAUSED"])
def test_stopped_or_paused_blocks_claim_but_archives_expired(bridge, state, monkeypatch):
    _, store, monitor, publish = bridge
    request, _, _ = publish("review")
    name = request["request_id"] + ".json"
    with store._transaction(write=True) as db:
        db.execute("UPDATE projects SET state = ?", (state,))
    assert monitor.scan() == {}
    assert monitor.activity() == {}
    assert (monitor.queue / "requests" / name).is_file()

    class AfterDeadline(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromisoformat(request["deadline_at"]) + timedelta(seconds=1)

    monkeypatch.setattr("backend.bridge_monitor.datetime", AfterDeadline)
    assert monitor.scan() == {}
    archived = monitor.queue / "done" / f"expired-requests-{name}"
    assert json.loads(archived.read_bytes()) == request


def test_review_input_only_contains_diff_and_criteria(bridge):
    _, _, monitor, publish = bridge
    request, event_id, _ = publish("review")
    request_id = UUID(request["request_id"])
    assert monitor.scan() == {"request_id": str(request_id)}
    assert monitor.operate("input", request_id, None) == {"diff": "", "criteria": [BOUNDARY.criterion]}
    assert monitor.activity()["reviewer"].provider == "claude-bridge"
    assert monitor.activity()["reviewer"].event_id == event_id


def proposal_result(request):
    return {
        **{field: request[field] for field in ("request_id", "idempotency_key", "provider")},
        "completed_at": datetime.now(UTC).isoformat(),
        "session_ref": "planner-session-123",
        "status": "ok",
        "value": {"task_id": BOUNDARY.key, "dedupe_key": "fixture-boundary", "criteria": [BOUNDARY.criterion]},
        "usage": {"calls": 1, "cost": "unknown", "input_tokens": None, "output_tokens": None},
    }


def test_propose_claim_input_and_finish(bridge):
    db, _, monitor, publish = bridge
    request, _, adapter = publish("propose")
    request_id = UUID(request["request_id"])
    assert monitor.scan() == {"request_id": str(request_id)}
    goal = f"{GOAL} {BOUNDARY.criterion}"
    assert monitor.operate("input", request_id, None) == {"goal": goal}

    result_file = db.parent / "result.json"
    result = proposal_result(request)
    result_file.write_text(json.dumps(result))
    monitor.operate("finish", request_id, result_file)
    assert json.loads((monitor.queue / "results" / f"{request_id}.json").read_bytes()) == result
    proposal = adapter.propose("planner", goal, task_id=f"{BOUNDARY.key}:{'a' * 64}", timeout_seconds=5)
    assert proposal.value.task_id == BOUNDARY.key
    assert proposal.value.dedupe_key == "fixture-boundary"
    assert proposal.value.criteria == (BOUNDARY.criterion,)


@pytest.mark.parametrize("overrides", [
    {"payload_override": {"goal": f"{GOAL} {COVERAGE.criterion}"}},
    {"payload_override": {"goal": f"{GOAL} {BOUNDARY.criterion}", "task_id": BOUNDARY.key}},
    {"provider": "codex-bridge"},
])
def test_propose_rejects_outside_fixture_allowlist(bridge, overrides):
    _, _, monitor, publish = bridge
    request, _, _ = publish("propose", **overrides)
    assert monitor.scan() == {}
    assert monitor.activity() == {}
    assert (monitor.queue / "requests" / f"{request['request_id']}.json").is_file()


@pytest.mark.parametrize(("value", "message"), [
    ({"verdict": "approved", "summary": "Met the criterion."}, "unexpected bridge result value"),
    ({"task_id": "fixture", "dedupe_key": "boundary", "criteria": [1]}, "invalid bridge result schema"),
])
def test_propose_rejects_invalid_result(bridge, value, message):
    db, _, monitor, publish = bridge
    request, _, _ = publish("propose")
    request_id = UUID(request["request_id"])
    assert monitor.scan() == {"request_id": str(request_id)}
    result_file = db.parent / "result.json"
    result_file.write_text(json.dumps({**proposal_result(request), "value": value}))
    with pytest.raises(BridgeError, match=message):
        monitor.operate("finish", request_id, result_file)
    assert not (monitor.queue / "results" / f"{request_id}.json").exists()


@pytest.mark.parametrize("field", ["task_id", "dedupe_key", "criteria"])
def test_propose_rejects_credential_markers(bridge, field):
    db, _, monitor, publish = bridge
    request, _, _ = publish("propose")
    request_id = UUID(request["request_id"])
    assert monitor.scan() == {"request_id": str(request_id)}
    result_file = db.parent / "result.json"
    result = proposal_result(request)
    marker = "Bearer synthetic-test-marker"
    result["value"][field] = [BOUNDARY.criterion, marker] if field == "criteria" else marker
    result_file.write_text(json.dumps(result))
    with pytest.raises(ValueError, match="payload contains a credential marker"):
        monitor.operate("finish", request_id, result_file)
    assert not (monitor.queue / "results" / f"{request_id}.json").exists()
