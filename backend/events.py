"""Shared event envelope for DESIGN.md §7."""

import json
import re
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    field_validator,
)


class EventType(StrEnum):
    AGENT_CREATED = "agent.created"
    AGENT_ROLE_CHANGED = "agent.role.changed"
    AGENT_STATUS_CHANGED = "agent.status.changed"
    DISCUSSION_STARTED = "discussion.started"
    MESSAGE_RECORDED = "message.recorded"
    DECISION_MADE = "decision.made"
    TASK_PROPOSED = "task.proposed"
    TASK_CLAIMED = "task.claimed"
    TASK_STATE_CHANGED = "task.state.changed"
    TOOL_STARTED = "tool.started"
    TOOL_COMPLETED = "tool.completed"
    EXPERIMENT_COMPLETED = "experiment.completed"
    VERIFICATION_COMPLETED = "verification.completed"
    TASK_REVIEW_COMPLETED = "task.review.completed"
    INTEGRATION_COMPLETED = "integration.completed"
    BUDGET_UPDATED = "budget.updated"
    RUN_CHECKPOINTED = "run.checkpointed"
    SYSTEM_PAUSED = "system.paused"
    SYSTEM_RESUMED = "system.resumed"
    SYSTEM_DEGRADED = "system.degraded"


EventMode = Literal["demo", "replay", "live"]
NonBlank = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1)]

MAX_PAYLOAD_BYTES = 16 * 1024
_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_CREDENTIAL_KEY = re.compile(
    r"(?:^|_)(?:password|passwd|secret|credential|credentials|authorization|"
    r"cookie|api_key|private_key|access_key|token)(?:_|$)"
)
_BLOCKED_KEY = re.compile(
    r"(?:^|_)(?:prompt|reasoning|"
    r"chain_of_thought|raw_log|full_log|logs|stdout|stderr)(?:_|$)"
)
_SAFE_METADATA_KEYS = {"evidence_refs", "prompt_ref", "log_ref", "token_count"}
_CREDENTIAL_MARKER = re.compile(
    r"\bbearer\s+\S|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"\b(?:https?|ssh)://[^\s/@]+:[^\s/@]+@|"
    r"\b(?:github_pat_|gh[pousr]_|sk-)[A-Za-z0-9_-]{12,}",
    re.IGNORECASE,
)


def check_sensitive_fields(payload: dict, *, event: bool = True) -> None:
    """Reject prohibited keys and credential markers without echoing values."""
    pending: list[JsonValue] = [payload]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            for key, item in value.items():
                normalized = re.sub(r"[^a-z0-9]+", "_", _CAMEL_BOUNDARY.sub("_", key).lower())
                if _CREDENTIAL_MARKER.search(key) or (
                    normalized not in _SAFE_METADATA_KEYS and (
                        _CREDENTIAL_KEY.search(normalized) or (event and _BLOCKED_KEY.search(normalized))
                    )
                ):
                    raise ValueError("payload contains a prohibited key")
                pending.append(item)
        elif isinstance(value, list):
            pending.extend(value)
        elif isinstance(value, str) and _CREDENTIAL_MARKER.search(value):
            raise ValueError("payload contains a credential marker")


class EventDraft(BaseModel):
    """Event fields supplied by the producer before the store assigns a sequence."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    schema_version: Literal[1]
    event_id: NonBlank
    timestamp: AwareDatetime
    type: EventType
    project_id: NonBlank
    agent_id: NonBlank | None = None
    task_id: NonBlank | None = None
    run_id: NonBlank | None = None
    correlation_id: NonBlank | None = None
    source: NonBlank
    mode: EventMode
    payload: dict[str, JsonValue]

    @field_validator("schema_version", mode="before")
    @classmethod
    def require_integer_version(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("schema_version must be an integer")
        return value

    @field_validator("timestamp", mode="before")
    @classmethod
    def require_text_or_datetime(cls, value: object) -> object:
        if not isinstance(value, (str, datetime)) or (
            isinstance(value, str) and not re.match(r"^\d{4}-\d{2}-\d{2}T", value)
        ):
            raise ValueError("timestamp must be a timezone-aware date-time")
        return value

    @field_validator("payload")
    @classmethod
    def validate_payload(cls, payload: dict[str, JsonValue]) -> dict[str, JsonValue]:
        check_sensitive_fields(payload)

        try:
            encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            size = len(encoded.encode("utf-8"))
        except ValueError:
            raise ValueError("payload must be valid UTF-8 JSON") from None
        if size > MAX_PAYLOAD_BYTES:
            raise ValueError("payload exceeds 16 KiB")
        return payload


class Event(EventDraft):
    sequence: Annotated[int, Field(strict=True, ge=1)]
