import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from time import monotonic, sleep
from uuid import uuid4

import pytest

from backend.bridge_adapter import BridgeAdapter, BridgeError, atomic_write
from backend.provider import Patch, Proposal, ProviderTimeout, Review, Usage

PATH = "fixtures/demo-repo/eligibility.py"
BASE = "a" * 40
DIFF = f"diff --git a/{PATH} b/{PATH}\n--- a/{PATH}\n+++ b/{PATH}\n@@ -1 +1 @@\n-old\n+new\n"
PATCH = {"diff": DIFF, "changed_files": [PATH]}
REVIEW = {"verdict": "approved", "summary": "Reviewed."}


@pytest.fixture
def adapter(tmp_path):
    return BridgeAdapter(tmp_path, "codex-bridge", allowed_paths=(PATH,), poll_seconds=0.005)


def claim(queue):
    end = monotonic() + 2
    while monotonic() < end:
        for path in (queue / "requests").glob("*.json"):
            claimed = queue / "claimed" / path.name
            path.rename(claimed)
            return json.loads(claimed.read_bytes())
        sleep(0.005)
    pytest.fail("no bridge request")


def bridge_response(request, value, **fields):
    return {
        "request_id": request["request_id"], "idempotency_key": request["idempotency_key"],
        "provider": request["provider"], "status": "ok", "value": value,
        "model": "test-model", "session_ref": "test-session",
        "completed_at": datetime.now(UTC).isoformat(),
        "usage": {"calls": 1, "input_tokens": None, "output_tokens": None, "cost": "unknown"},
        **fields,
    }


def respond(queue, request, value, **fields):
    data = bridge_response(request, value, **fields)
    atomic_write(queue / "results" / f'{request["request_id"]}.json', json.dumps(data).encode())


def implement(adapter, timeout=3, attempt=1):
    return adapter.implement("worker", "fixture-task", BASE, None, timeout_seconds=timeout, attempt=attempt)


@pytest.mark.parametrize("operation,value,expected", [
    ("implement", PATCH, Patch(DIFF, (PATH,))),
    ("review", REVIEW, Review("approved", "Reviewed.")),
    ("propose", {"task_id": "fixture", "dedupe_key": "fixture", "criteria": ["Focused change"]},
     Proposal("fixture", "fixture", ("Focused change",))),
])
def test_success(adapter, operation, value, expected):
    arguments = {
        "implement": ("worker", "fixture-task", BASE, None),
        "review": ("reviewer", "fixture-task", Patch(DIFF, (PATH,))),
        "propose": ("planner", "Improve the fixture"),
    }
    with ThreadPoolExecutor() as executor:
        future = executor.submit(getattr(adapter, operation), *arguments[operation], timeout_seconds=3)
        request = claim(adapter.queue)
        assert request["operation"] == operation
        respond(adapter.queue, request, value)
        result = future.result()
    assert result.value == expected
    assert result.provider == "codex-bridge"
    assert result.model == "test-model"
    assert result.session_ref == "test-session"
    assert result.usage == Usage(1, None, None, "unknown")


@pytest.mark.parametrize("fields", [
    {"request_id": str(uuid4())},
    {"idempotency_key": "other"},
    {"provider": "claude-bridge"},
    {"completed_at": None},
    {"value": {"diff": 1, "changed_files": [PATH]}},
    {"value": {"diff": DIFF, "changed_files": ["backend/provider.py"]}},
    {"value": {"diff": DIFF + DIFF.replace(PATH, "backend/provider.py"), "changed_files": [PATH]}},
    {"value": {"diff": DIFF.replace(f"--- a/{PATH}", "--- a/backend/provider.py"),
               "changed_files": [PATH]}},
    {"value": {"diff": DIFF.replace("+new", "+" + "é" * 9000), "changed_files": [PATH]}},
])
def test_invalid_result_rejected(adapter, fields):
    with ThreadPoolExecutor() as executor:
        future = executor.submit(implement, adapter)
        request = claim(adapter.queue)
        respond(adapter.queue, request, fields.get("value", PATCH),
                **{key: value for key, value in fields.items() if key != "value"})
        with pytest.raises(BridgeError):
            future.result()
    assert not list((adapter.queue / "done").glob("result-*.json"))
    respond(adapter.queue, request, PATCH)
    assert implement(adapter).value == Patch(DIFF, (PATH,))


def test_deadline_and_late_result(adapter):
    with pytest.raises(ProviderTimeout):
        implement(adapter, timeout=0.05)
    request = claim(adapter.queue)
    respond(adapter.queue, request, PATCH)
    with pytest.raises(ProviderTimeout):
        implement(adapter)
    assert not list((adapter.queue / "requests").glob("*.json"))
    assert not list((adapter.queue / "done").glob("result-*.json"))
    with ThreadPoolExecutor() as executor:
        future = executor.submit(implement, adapter, attempt=2)
        retry = claim(adapter.queue)
        assert retry["idempotency_key"] != request["idempotency_key"]
        respond(adapter.queue, retry, PATCH)
        assert future.result().value == Patch(DIFF, (PATH,))


def test_claimed_request_and_first_valid_result_are_reused(adapter):
    queue = adapter.queue
    second_adapter = BridgeAdapter(queue, adapter.provider, allowed_paths=(PATH,), poll_seconds=0.005)
    with ThreadPoolExecutor() as executor:
        first = executor.submit(implement, adapter)
        request = claim(queue)
        retry = executor.submit(implement, second_adapter)
        respond(queue, request, PATCH)
        initial = first.result()
        assert retry.result() == initial
    (queue / "claimed" / f'{request["request_id"]}.json').unlink()
    respond(queue, request, {**PATCH, "diff": DIFF.replace("+new", "+duplicate")})
    assert implement(second_adapter) == initial
    assert not list((queue / "requests").glob("*.json"))
    assert len(list((queue / "done").glob(".request-*.json"))) == 1
