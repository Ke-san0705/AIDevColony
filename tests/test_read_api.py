import json
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.demo import AGENTS, PROJECT, seed_demo
from backend.event_store import MAX_SEQUENCE, EventStore
from backend.events import EventDraft, EventType
from backend.policy import DEFAULT_POLICY_PATH, load_policy
from backend.projection import project_events
from backend.tick import reduce_tick

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def seeded(tmp_path):
    store = EventStore(tmp_path / "demo.db", reduce_tick)
    task_id = seed_demo(store, load_policy(DEFAULT_POLICY_PATH), "coverage")
    return store, task_id


def record(store, event_id, *, mode="demo", **references):
    return store.append(EventDraft(
        schema_version=1, event_id=event_id, timestamp=datetime.now(UTC),
        type=EventType.TOOL_COMPLETED, project_id=PROJECT, source="test",
        mode=mode, payload={"operation": "observe"}, **references,
    ))


def test_read_endpoints(seeded):
    store, task_id = seeded
    agent_id = AGENTS[0][0]
    events = store.read(PROJECT)
    run_id = next(event.run_id for event in events if event.run_id)
    with TestClient(create_app(store.path)) as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        assert client.get("/readyz").json() == {"status": "ok"}
        assert [item["project_id"] for item in client.get("/api/projects").json()] == [PROJECT]

        base = f"/api/projects/{PROJECT}"
        snapshot = client.get(base + "/snapshot").json()
        assert snapshot == {"project_id": PROJECT, "sequence": events[-1].sequence, "state": {}}

        timeline = client.get(base + "/timeline").json()
        assert timeline == client.get(base + "/events").json()
        assert timeline["events"] == [event.model_dump(mode="json") for event in events]

        assert client.get(f"/api/agents/{agent_id}").json()["record"]["provider"] == "mock"
        assert client.get(f"/api/tasks/{task_id}").json()["record"]["criteria"]
        run = client.get(f"/api/runs/{run_id}").json()
        assert run["record"] is None
        assert run["events"] and all(item["run_id"] == run_id for item in run["events"])
        budget = client.get(base + "/budget").json()
        reservation = next(event for event in events if event.type == EventType.BUDGET_UPDATED)
        assert budget["provider_calls_reserved"] == int(
            budget["utc_day"] == reservation.timestamp.astimezone(UTC).date().isoformat()
        )
        assert budget["active_runs"] == 0
        assert budget["limits"] is None


def test_ui_snapshot_tracks_projection_after_new_event(seeded):
    store, _ = seeded
    agent_id = AGENTS[0][0]
    path = f"/api/projects/{PROJECT}/snapshot/ui"
    with TestClient(create_app(store.path)) as client:
        before = client.get(path).json()
        assert before == project_events(store.read(PROJECT)).model_dump(mode="json")
        event = store.append(EventDraft(
            schema_version=1, event_id="ui-waiting", timestamp=datetime.now(UTC),
            type=EventType.AGENT_STATUS_CHANGED, project_id=PROJECT, source="test",
            mode="demo", payload={"to": "WAITING"}, agent_id=agent_id,
        ))
        after = client.get(path).json()
        assert after == project_events(store.read(PROJECT)).model_dump(mode="json")
        assert after["last_sync_cursor"] == event.sequence
        assert after["agents"][agent_id]["room"]["value"] == "lounge"
        assert after["agents"][agent_id]["status"]["value"] == "WAITING"
        assert client.get("/api/projects/missing/snapshot/ui").status_code == 404


def test_live_mode_events_without_entity_rows(seeded):
    store, _ = seeded
    live = record(store, "live-evidence", mode="live", agent_id="live-agent",
                  task_id="live-task", run_id="live-run")
    with TestClient(create_app(store.path)) as client:
        for plural, id_field, entity_id in (
            ("agents", "agent_id", "live-agent"),
            ("tasks", "task_id", "live-task"),
            ("runs", "run_id", "live-run"),
        ):
            response = client.get(f"/api/{plural}/{entity_id}")
            assert response.json() == {
                "project_id": PROJECT, id_field: entity_id, "record": None,
                "events": [live.model_dump(mode="json")],
            }


def test_cursor_resume_and_deduplication(seeded):
    store, _ = seeded
    base = f"/api/projects/{PROJECT}"
    with TestClient(create_app(store.path)) as client:
        before = client.get(base + "/events").json()
        cursor = client.get(base + "/snapshot").json()["sequence"]
        assert cursor == before["next_cursor"]
        new = [record(store, f"new-{i}") for i in range(3)]
        after = client.get(base + "/events", params={"after": cursor}).json()
        assert after == {
            "events": [event.model_dump(mode="json") for event in new],
            "next_cursor": new[-1].sequence,
        }

        overlap = client.get(base + "/events", params={"after": cursor - 1}).json()["events"]
        for key in ("event_id", "sequence"):
            combined = {event[key]: event for event in before["events"] + overlap}
            assert list(combined.values()) == client.get(base + "/events").json()["events"]
        assert client.get(base + "/events", params={"after": new[-1].sequence}).json() == {
            "events": [], "next_cursor": new[-1].sequence,
        }


def test_errors_and_project_scope(seeded):
    store, _ = seeded
    store.create_project("other", repo_ref="local/demo", goal="Another project",
                         default_branch="main", state="running")
    agent_id = AGENTS[0][0]
    store.append(EventDraft(
        schema_version=1, event_id="other-agent", timestamp=datetime.now(UTC),
        type=EventType.AGENT_CREATED, project_id="other", source="test",
        mode="demo", payload={}, agent_id=agent_id,
    ))
    with TestClient(create_app(store.path)) as client:
        for suffix in ("snapshot", "events", "events/stream", "timeline", "budget"):
            assert client.get(f"/api/projects/missing/{suffix}").status_code == 404
        for plural in ("agents", "tasks", "runs"):
            assert client.get(f"/api/{plural}/missing").status_code == 404
        for after in (-1, MAX_SEQUENCE + 1, "invalid"):
            cases = ("events", "events/stream", "timeline")
            for suffix in cases:
                assert client.get(f"/api/projects/{PROJECT}/{suffix}", params={"after": after}).status_code == 422
        assert client.get(f"/api/projects/{PROJECT}/events/stream",
                          headers={"Last-Event-ID": "bad"}).status_code == 422
        assert client.get("/api/projects/other/snapshot").json()["sequence"] == 1
        assert client.get(f"/api/agents/{agent_id}").status_code == 409
        assert client.get(f"/api/agents/{agent_id}", params={"project_id": "other"}).json()["record"] is None


def test_ready_does_not_create_database(tmp_path):
    path = tmp_path / "missing.db"
    with TestClient(create_app(path)) as client:
        assert client.get("/healthz").status_code == 200
        assert client.get("/readyz").status_code == 503
        assert client.get("/api/projects").status_code == 503
        assert not path.exists()
        EventStore(path, reduce_tick)
        assert client.get("/readyz").status_code == 200
        assert client.get("/api/projects").json() == []


def read_sse_event(lines):
    fields = {}
    for line in lines:
        if line and not line.startswith(":"):
            name, _, value = line.partition(": ")
            fields[name] = value
        elif not line and fields:
            return int(fields["id"]), json.loads(fields["data"])
    raise AssertionError("SSE stream ended before an event arrived")


def test_serve_sse_appends_and_reconnects(seeded):
    store, _ = seeded
    cursor = store.rebuild(PROJECT).sequence
    historical = record(store, "historical")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    server = subprocess.Popen(
        [sys.executable, "-m", "backend", "serve", "--db", str(store.path), "--port", str(port)],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=5, trust_env=False) as client:
            deadline = time.monotonic() + 10
            while True:
                try:
                    assert client.get("/readyz").status_code == 200
                    break
                except httpx.ConnectError:
                    if server.poll() is not None or time.monotonic() > deadline:
                        pytest.fail("serve did not start")
                    time.sleep(0.05)

            path = f"/api/projects/{PROJECT}/events/stream"
            with client.stream("GET", path, params={"after": cursor}) as response:
                assert response.status_code == 200
                assert response.headers["content-type"].startswith("text/event-stream")
                lines = iter(response.iter_lines())
                assert read_sse_event(lines) == (historical.sequence, historical.model_dump(mode="json"))
                fresh = record(store, "fresh")
                assert read_sse_event(lines) == (fresh.sequence, fresh.model_dump(mode="json"))

            missed = record(store, "during-disconnect")
            with client.stream("GET", path, params={"after": cursor},
                               headers={"Last-Event-ID": str(fresh.sequence)}) as response:
                assert read_sse_event(iter(response.iter_lines())) == (
                    missed.sequence, missed.model_dump(mode="json"),
                )
    finally:
        server.terminate()
        server.communicate(timeout=10)


def test_openapi_matches_documented_contract(tmp_path):
    doc = (ROOT / "docs/API_CONTRACT.md").read_text(encoding="utf-8")
    contract = json.loads(doc.split("```json\n", 1)[1].split("\n```", 1)[0])
    with TestClient(create_app(tmp_path / "unused.db")) as client:
        assert client.get("/openapi.json").json() == contract


def test_project_commands_are_atomic_and_idempotent(seeded):
    store, _ = seeded
    base = f"/api/projects/{PROJECT}"
    first_cursor = store.rebuild(PROJECT).sequence
    options = {"base_url": "http://localhost", "client": ("127.0.0.1", 50000)}
    with TestClient(create_app(store.path), **options) as client:
        pause = {"command": "pause", "idempotency_key": "pause-1"}
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: client.post(base + "/commands", json=pause), range(2)))
        assert [response.status_code for response in responses] == [200, 200]
        paused = responses[0].json()
        assert responses[1].json() == paused
        assert paused["type"] == "system.paused"
        assert paused["payload"]["to"] == "PAUSED"

        for command, expected in [("resume", "RUNNING"), ("stop", "STOPPED")]:
            response = client.post(base + "/commands", json={"command": command, "idempotency_key": command})
            assert response.status_code == 200
            assert response.json()["payload"]["to"] == expected

        goal = {"command": "set_goal", "idempotency_key": "goal-1", "goal": "New objective"}
        changed = client.post(base + "/commands", json=goal)
        assert changed.status_code == 200
        assert changed.json()["payload"] == {"command": "set_goal", "goal": "New objective"}

    with TestClient(create_app(store.path), **options) as client:
        assert client.post(base + "/commands", json=pause).json() == paused
        assert client.post(base + "/commands", json=goal).json() == changed.json()
        assert client.post(base + "/commands", json={**goal, "goal": "Different"}).status_code == 409
        assert client.get("/api/projects").json()[0]["state"] == "STOPPED"
        assert client.get("/api/projects").json()[0]["goal"] == "New objective"
        assert client.get(base + "/snapshot/ui").json()["goal"]["event_id"] == changed.json()["event_id"]
        audits = client.get(base + "/events", params={"after": first_cursor}).json()["events"]
        assert [event["type"] for event in audits] == [
            "system.paused", "system.resumed", "system.paused", "run.checkpointed",
        ]
        assert all(event["source"] == "local_operator" for event in audits)


def test_command_validation_and_local_access(seeded):
    store, _ = seeded
    path = f"/api/projects/{PROJECT}/commands"
    body = {"command": "pause", "idempotency_key": "pause"}
    cursor = store.rebuild(PROJECT).sequence
    with TestClient(create_app(store.path), base_url="http://localhost",
                    client=("127.0.0.1", 50000)) as client:
        for invalid in ({"command": "pause"}, {**body, "idempotency_key": " "},
                        {**body, "command": "restart"}, {**body, "command": "set_goal"},
                        {**body, "command": "set_goal", "goal": "Bearer dummy-secret"}):
            assert client.post(path, json=invalid).status_code == 422
        assert client.post(path, json=body, headers={"Origin": "https://other.example"}).status_code == 403
        assert client.post(path, json=body, headers={"Host": "other.example"}).status_code == 403
        assert client.post(path, content=json.dumps(body)).status_code == 415
        assert client.post("/api/projects/unknown/commands", json=body).status_code == 404
    with TestClient(create_app(store.path), base_url="http://localhost",
                    client=("192.0.2.10", 50000)) as client:
        assert client.post(path, json=body).status_code == 403
    assert store.read(PROJECT, after=cursor) == []


@pytest.mark.parametrize("state", ["BUDGET_EXHAUSTED", "DEGRADED"])
def test_commands_preserve_recovery_required_state(tmp_path, state):
    store = EventStore(tmp_path / "control.db", reduce_tick)
    store.create_project(PROJECT, repo_ref="local/demo", goal="demo", default_branch="main", state=state)
    with TestClient(create_app(store.path), base_url="http://localhost",
                    client=("127.0.0.1", 50000)) as client:
        for command in ("resume", "pause", "stop"):
            response = client.post(f"/api/projects/{PROJECT}/commands",
                                   json={"command": command, "idempotency_key": command})
            assert response.status_code == 409
        assert client.get("/api/projects").json()[0]["state"] == state
    assert store.read(PROJECT) == []
