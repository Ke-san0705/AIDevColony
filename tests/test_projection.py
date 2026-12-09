from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.demo import IMPLEMENTER, PROJECT, seed_demo
from backend.event_store import EventStore
from backend.events import Event, EventDraft, EventType
from backend.policy import load_policy
from backend.projection import Room, project_events
from backend.state_machine import OrganizationState, TaskState
from backend.tick import reduce_tick, tick

NOW = datetime(2026, 12, 9, tzinfo=UTC)


def event(sequence, kind, payload=None, **context):
    return Event(
        schema_version=1, event_id=f"evt-{sequence}", sequence=sequence, timestamp=NOW,
        type=kind, payload=payload or {},
        **({"project_id": PROJECT, "mode": "demo", "source": "test"} | context),
    )


@pytest.mark.parametrize(("kind", "payload", "room"), [
    (EventType.AGENT_CREATED, {"role": "implement"}, Room.LOUNGE),
    (EventType.DISCUSSION_STARTED, {}, Room.MEETING),
    (EventType.MESSAGE_RECORDED, {}, Room.MEETING),
    (EventType.AGENT_ROLE_CHANGED, {"role": "review"}, Room.VERIFICATION),
    (EventType.TASK_CLAIMED, {}, Room.DEVELOPMENT),
    (EventType.TOOL_STARTED, {"operation": "research"}, Room.RESEARCH),
    (EventType.TOOL_COMPLETED, {"operation": "run_command"}, Room.DEVELOPMENT),
    (EventType.TOOL_STARTED, {"operation": "parallel_experiment"}, Room.EXPERIMENT),
    (EventType.EXPERIMENT_COMPLETED, {}, Room.EXPERIMENT),
    (EventType.TOOL_STARTED, {"operation": "memory_lookup"}, Room.LIBRARY),
    (EventType.RUN_CHECKPOINTED, {"state": "REFLECT"}, Room.LIBRARY),
    (EventType.VERIFICATION_COMPLETED, {}, Room.VERIFICATION),
    (EventType.TASK_REVIEW_COMPLETED, {}, Room.VERIFICATION),
    (EventType.AGENT_STATUS_CHANGED, {"to": "WAITING"}, Room.LOUNGE),
    (EventType.TASK_STATE_CHANGED, {"to": "BLOCKED"}, Room.LOUNGE),
    (EventType.AGENT_STATUS_CHANGED, {"status": "error"}, Room.LOUNGE),
])
def test_room_mapping(kind, payload, room):
    created = event(1, EventType.AGENT_CREATED, {"role": "implement"}, agent_id="worker")
    activity = event(2, kind, payload, agent_id="worker", task_id="work")
    agent = project_events([created, activity]).agents["worker"]
    assert agent.room.value == room
    source = created if kind == EventType.AGENT_CREATED else activity
    assert agent.room.event_id == source.event_id


def test_discussion_and_role_handoff_have_explicit_sources():
    events = [
        event(1, EventType.AGENT_CREATED, {"role": "implement"}, agent_id="worker"),
        event(2, EventType.DISCUSSION_STARTED,
              {"topic": "rework", "participant_ids": ["worker", "planner"]}, correlation_id="round"),
        event(3, EventType.MESSAGE_RECORDED,
              {"summary": "境界値テストを追加します", "body": "unpublished body", "intent": "VOLUNTEER"},
              agent_id="planner", correlation_id="round"),
        event(4, EventType.MESSAGE_RECORDED,
              {"summary": ["invalid summary"], "text": "unpublished text", "intent": "OBJECT"},
              agent_id="worker", correlation_id="round"),
        event(5, EventType.DECISION_MADE,
              {"decision": "handoff", "minority_opinion": "要再確認"}, correlation_id="round"),
        event(6, EventType.AGENT_ROLE_CHANGED,
              {"role": "implement", "from_agent_id": "worker", "to_agent_id": "planner"},
              correlation_id="round"),
        event(7, EventType.DISCUSSION_STARTED, {"topic": "second round"}, correlation_id="round"),
        event(8, EventType.TASK_REVIEW_COMPLETED,
              {"summary": "review summary", "verdict": "approved"}, task_id="work"),
    ]
    meeting = project_events(events[:2])
    assert [agent.room.event_id for agent in meeting.agents.values()] == ["evt-2", "evt-2"]

    view = project_events(events)
    assert list(view.discussions) == ["evt-2", "evt-7"]
    entries = view.discussions["evt-2"].entries
    assert entries[1].fields["summary"] == events[2].payload["summary"]
    assert entries[1].event_id == events[2].event_id
    assert entries[2].fields == {"intent": "OBJECT"}
    assert entries[3].fields["minority_opinion"] == "要再確認"
    assert view.agents["worker"].role.value is None
    assert view.agents["planner"].role.value == "implement"
    assert view.agents["planner"].room.value == Room.DEVELOPMENT
    assert view.tasks["work"].state is None
    for excluded in ("unpublished body", "unpublished text", "review summary", "invalid summary"):
        assert excluded not in view.model_dump_json()


def test_assignments_attempts_usage_budget_and_organization():
    events = [
        event(1, EventType.TASK_PROPOSED, task_id="task"),
        event(2, EventType.TASK_CLAIMED, task_id="task", agent_id="worker"),
        event(3, EventType.TASK_STATE_CHANGED, {"to": "RETRY_WAIT"}, task_id="task"),
        event(4, EventType.TASK_CLAIMED, task_id="task", agent_id="successor"),
        event(5, EventType.TOOL_COMPLETED, {
            "operation": "implement", "model": "test-model", "session_ref": "test-session",
            "usage": {"input": {"token_count": 12, "ignored": "internal"}, "cost_usd": "unknown"},
        }, task_id="task", agent_id="successor"),
        event(6, EventType.VERIFICATION_COMPLETED,
              {"passed": False, "evidence_refs": ["artifact:report"]}, task_id="task"),
        event(7, EventType.BUDGET_UPDATED, {"provider_calls_reserved": 1, "cost": "unknown"}),
        event(8, EventType.BUDGET_UPDATED, {"remaining": 0, "consumption": {"calls": 2}}),
        event(9, EventType.SYSTEM_PAUSED, {"to": "STOPPING"}),
        event(10, EventType.RUN_CHECKPOINTED, {"state": "WAITING"}),
    ]
    view = project_events(events)
    task = view.tasks["task"]
    assert task.state.value == TaskState.CLAIMED
    assert task.attempts.value == 2
    assert task.assignee.event_id == "evt-4"
    assert not view.agents["worker"].task_ids
    successor = view.agents["successor"]
    assert successor.task_ids[0].value == "task"
    assert successor.model.value == "test-model"
    assert successor.session_ref.value == "test-session"
    assert successor.usage[0].value == {"input": {"token_count": 12}, "cost_usd": "unknown"}
    assert task.evidence[0].event_id == "evt-6"
    assert task.evidence[0].value == {"passed": False, "evidence_refs": ["artifact:report"]}
    assert view.budget.reservations[0].event_id == "evt-7"
    assert view.budget.remaining.value == 0
    assert view.budget.consumption.value == {"calls": 2}
    assert view.organization_state.value == OrganizationState.STOPPING
    assert view.activity_state.value == "WAITING"


def test_empty_and_replay_input():
    empty = project_events([])
    assert (empty.last_sync_cursor, empty.last_sync_event_id, empty.mode) == (0, None, None)
    assert not (empty.agents or empty.tasks or empty.discussions or empty.organization_state)

    demo = event(1, EventType.TASK_CLAIMED, task_id="task", agent_id="worker")
    live = event(2, EventType.SYSTEM_RESUMED, mode="live")
    expected = project_events([demo, live])
    assert expected.mode.value == "live"
    assert expected.tasks["task"].assignee.mode == "demo"
    assert expected.last_sync_cursor == 2
    assert expected.last_sync_event_id == "evt-2"
    assert expected.last_sync_timestamp == NOW
    assert expected.model_dump_json() == project_events(iter([demo, live, demo])).model_dump_json()
    assert expected.tasks["task"].attempts.value == 1

    with pytest.raises(ValueError, match="increasing sequences"):
        project_events([live, demo])
    with pytest.raises(ValueError, match="unique event IDs"):
        project_events([demo, live.model_copy(update={"event_id": demo.event_id})])
    with pytest.raises(ValueError, match="one project"):
        project_events([demo, live.model_copy(update={"project_id": "other"})])


def test_project_sqlite_and_api_replay(tmp_path):
    store = EventStore(tmp_path / "projection.db", reduce_tick)
    policy = load_policy()
    task_id = seed_demo(store, policy, "bug")
    base = f"/api/projects/{PROJECT}/events"
    with TestClient(create_app(store.path)) as client:
        first = client.get(base).json()
        tick(store, PROJECT, IMPLEMENTER, policy)
        second = client.get(base, params={"after": first["next_cursor"]}).json()

    persisted = store.read(PROJECT)
    original = [item.model_dump_json() for item in persisted]
    view = project_events(persisted)
    replay = project_events(
        Event.model_validate(item) for item in first["events"] + second["events"]
    )
    assert view.model_dump_json() == replay.model_dump_json()
    assert [item.model_dump_json() for item in persisted] == original
    assert view.last_sync_cursor == second["next_cursor"]
    assert view.mode.value == "demo"
    task = view.tasks[task_id]
    assert task.state.value == TaskState.SUCCEEDED
    assert task.assignee.value is None
    assert task.attempts.value >= 1
    assert view.budget.reservations
    assert view.agents[IMPLEMENTER].usage
    by_id = {item.event_id: item for item in persisted}
    messages = [
        entry for discussion in view.discussions.values() for entry in discussion.entries
        if entry.type == EventType.MESSAGE_RECORDED
    ]
    assert messages
    for entry in messages:
        source = by_id[entry.event_id]
        assert entry.fields["intent"] == source.payload["intent"]
        assert "summary" not in entry.fields

    for item in task.evidence:
        source = by_id[item.event_id]
        assert item.mode == source.mode
        assert all(source.payload[key] == value for key, value in item.value.items())


def test_ui_snapshot_replays_a_read_only_prefix(tmp_path):
    db = tmp_path / "replay.db"
    store = EventStore(db, reducer=reduce_tick)
    store.create_project(PROJECT, repo_ref="local/demo", goal="Replay", default_branch="main", state="running")
    records = [
        store.append(EventDraft.model_validate(item.model_dump(exclude={"sequence"})))
        for item in [
            event(1, EventType.RUN_CHECKPOINTED, {"state": "DISCOVER"}),
            event(2, EventType.RUN_CHECKPOINTED, {"state": "WAITING"}),
            event(3, EventType.AGENT_STATUS_CHANGED, {"to": "running"}, agent_id="worker"),
        ]
    ]
    endpoint = f"/api/projects/{PROJECT}/snapshot/ui"
    with TestClient(create_app(db)) as client:
        empty = client.get(endpoint, params={"through": 0}).json()
        assert empty["last_sync_cursor"] == 0
        assert empty["activity_state"] is None
        waiting = client.get(endpoint, params={"through": records[1].sequence}).json()
        assert waiting["activity_state"]["value"] == "WAITING"
        assert waiting["last_sync_event_id"] == records[1].event_id
        assert waiting["agents"] == {}
        assert client.get(endpoint).json()["agents"]["worker"]["status"]["value"] == "running"
        assert client.get(endpoint, params={"through": -1}).status_code == 422
    assert store.read(PROJECT) == records
