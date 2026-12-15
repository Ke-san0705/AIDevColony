import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.events import MAX_PAYLOAD_BYTES, Event, EventType

DOCS = Path(__file__).resolve().parents[1] / "docs"


@pytest.fixture
def event_data():
    return {
        "schema_version": 1,
        "event_id": "evt_01",
        "sequence": 1,
        "timestamp": "2026-12-08T04:30:00Z",
        "type": "task.review.completed",
        "project_id": "demo",
        "agent_id": "reviewer-02",
        "task_id": "task-03",
        "run_id": "run-09",
        "correlation_id": "corr-03",
        "source": "mock_adapter",
        "mode": "demo",
        "payload": {
            "verdict": "changes_requested",
            "evidence_refs": ["artifact:test-report"],
        },
    }


@pytest.mark.parametrize("event_type", list(EventType))
def test_event_json_round_trip(event_data, event_type):
    event_data["type"] = event_type.value
    event = Event.model_validate(event_data)

    assert event.type is event_type
    assert Event.model_validate_json(event.model_dump_json()) == event


@pytest.mark.parametrize(
    "field",
    ["schema_version", "event_id", "sequence", "timestamp", "type",
     "project_id", "source", "mode", "payload"],
)
def test_required_field(event_data, field):
    del event_data[field]

    with pytest.raises(ValidationError, match="Field required") as error:
        Event.model_validate(event_data)
    assert error.value.errors(include_input=False)[0]["loc"] == (field,)


def test_project_level_event(event_data):
    for field in ("agent_id", "task_id", "run_id", "correlation_id"):
        del event_data[field]
    event_data["type"] = "system.paused"

    assert Event.model_validate(event_data).task_id is None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema_version", 2),
        ("schema_version", True),
        ("schema_version", 1.0),
        ("schema_version", "1"),
        ("type", "unknown.event"),
        ("sequence", 0),
        ("sequence", True),
        ("timestamp", "2026-12-08T04:30:00"),
        ("timestamp", 1234),
        ("mode", "test"),
        ("project_id", " "),
        ("payload", []),
        ("payload", {"cost": float("nan")}),
    ],
)
def test_invalid_fields(event_data, field, value):
    event_data[field] = value

    with pytest.raises(ValidationError):
        Event.model_validate(event_data)


@pytest.mark.parametrize("key", ["apiKey", "APIKey", "raw-log", "fullPrompt", "Authorization"])
def test_rejects_prohibited_keys_inside_arrays(event_data, key):
    event_data["payload"] = {"items": [{key: "placeholder"}]}

    with pytest.raises(ValidationError, match="payload contains a prohibited key") as error:
        Event.model_validate(event_data)
    assert "placeholder" not in str(error.value)


def test_rejects_credential_marker_in_text(event_data):
    event_data["payload"] = {"summary": "Authorization: Bearer [omitted]"}

    with pytest.raises(ValidationError, match="payload contains a credential marker"):
        Event.model_validate(event_data)


def test_payload_size_is_counted_in_utf8_bytes(event_data):
    event_data["payload"] = {"text": "あ" * (MAX_PAYLOAD_BYTES // 3)}

    with pytest.raises(ValidationError, match="payload exceeds 16 KiB"):
        Event.model_validate(event_data)


def test_event_types_match_design_and_schema_doc():
    design = (DOCS / "DESIGN.md").read_text(encoding="utf-8")
    schema = (DOCS / "EVENT_SCHEMA.md").read_text(encoding="utf-8")
    design_types = re.search(r"^最低限のイベント種別：(.*)$", design, re.MULTILINE)
    assert design_types is not None
    documented_types = re.findall(r"^- `([a-z.]+)`$", schema, re.MULTILINE)
    assert [event.value for event in EventType] == re.findall(r"`([a-z.]+)`", design_types[1])
    assert [event.value for event in EventType] == documented_types
