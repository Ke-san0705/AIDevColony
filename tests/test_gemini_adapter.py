"""Exercise the Gemini adapter against scripted HTTP responses on loopback."""

from dataclasses import replace
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from queue import Queue
import subprocess
import sys
from threading import Event, Thread
from time import monotonic

import pytest

from backend import gemini_adapter
from backend.demo import usage_payload
from backend.event_store import EventStore
from backend.events import EventDraft, EventType
from backend.gemini_adapter import GEMINI_MODELS, GeminiAdapter, GeminiError, GeminiRateLimit
from backend.live import GOAL, PROJECT, run_live_sessions
from backend.policy import PolicyConfig, load_policy
from backend.provider import Patch, Proposal, ProviderAdapter, ProviderTimeout, Review, Usage
from backend.provider import TestReport as PatchTestReport

FAKE_KEY = "dummy-key-for-mock-http"
RAW_PROMPT = "private test prompt"


def response(text="generated text", **metadata):
    return {
        "candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}],
        **metadata,
    }


@pytest.fixture
def http(monkeypatch):
    replies = Queue()
    requests = []
    release = Event()
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    for name in ("http_proxy", "https_proxy", "all_proxy", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.upper(), raising=False)
    monkeypatch.setenv("NETRC", "/dev/null")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_CONNECT(self):
            requests.append((self.path, self.headers.get("x-goog-api-key"), None))
            self.send_error(502)

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, self.headers["x-goog-api-key"], body))
            status, payload, stall = replies.get_nowait()
            encoded = json.dumps(payload).encode()
            if stall == "headers":
                return release.wait(5)
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            if stall == "body":
                return release.wait(5)
            try:
                self.wfile.write(encoded)
            except (BrokenPipeError, ConnectionResetError):
                pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        worker.start()
        monkeypatch.setattr(gemini_adapter, "_API_ROOT", f"http://127.0.0.1:{server.server_port}/v1beta")
        try:
            yield replies, requests
        finally:
            release.set()
            server.shutdown()
            worker.join()


def paths(*models):
    return [f"/v1beta/models/{model}:generateContent" for model in models]


def test_http_proxy_and_no_proxy(http, monkeypatch):
    replies, requests = http
    proxy_url = gemini_adapter._API_ROOT.removesuffix("/v1beta")
    monkeypatch.setenv("HTTP_PROXY", proxy_url)
    monkeypatch.setattr(gemini_adapter, "_API_ROOT", "http://gemini.invalid/v1beta")
    replies.put((200, response(), None))

    assert GeminiAdapter().generate(RAW_PROMPT, timeout_seconds=2).value == "generated text"
    assert requests[0][0] == f"http://gemini.invalid{paths(GEMINI_MODELS[0])[0]}"

    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setattr(gemini_adapter, "_API_ROOT", f"{proxy_url}/v1beta")
    replies.put((200, response(), None))

    assert GeminiAdapter().generate(RAW_PROMPT, timeout_seconds=2).value == "generated text"
    assert requests[1][0] == paths(GEMINI_MODELS[0])[0]


def test_https_proxy_uses_connect_without_api_key(http, monkeypatch):
    _, requests = http
    monkeypatch.setenv("HTTPS_PROXY", gemini_adapter._API_ROOT.removesuffix("/v1beta"))
    monkeypatch.setattr(gemini_adapter, "_API_ROOT", "https://gemini.invalid/v1beta")

    with pytest.raises(GeminiError, match="request or response was invalid"):
        GeminiAdapter().generate(RAW_PROMPT, timeout_seconds=2)

    assert requests == [("gemini.invalid:443", None, None)]


def test_generate_falls_back_in_order_and_records_safe_usage(http, tmp_path, caplog, capsys):
    replies, requests = http
    for _ in range(2):
        replies.put((503, {"error": f"{FAKE_KEY} {RAW_PROMPT}"}, None))
    replies.put((200, response(usageMetadata={"promptTokenCount": 8, "candidatesTokenCount": 0}), None))
    with caplog.at_level(logging.DEBUG):
        result = GeminiAdapter().generate(RAW_PROMPT, timeout_seconds=2)
    assert result.value == "generated text"
    assert result.usage == Usage(calls=3, input_tokens=8, output_tokens=0, cost_usd="unknown")
    assert [path for path, _, _ in requests] == paths(*GEMINI_MODELS)
    for _, key, body in requests:
        assert key == FAKE_KEY
        assert body == {"contents": [{"role": "user", "parts": [{"text": RAW_PROMPT}]}]}

    store = EventStore(tmp_path / "events.db", lambda state, event: state)
    store.create_project("test", repo_ref="test/repo", goal="test", default_branch="main", state="RUNNING")
    store.append(EventDraft(
        schema_version=1, event_id="gemini-usage", timestamp="2026-12-08T00:00:00Z",
        type=EventType.TOOL_COMPLETED, project_id="test", source="gemini_adapter",
        mode="live", payload={"usage": usage_payload(result.usage)},
    ))
    events = store.read("test")
    assert [event.payload for event in events] == [{"usage": usage_payload(result.usage)}]
    stdout, stderr = capsys.readouterr()
    output = "".join(event.model_dump_json() for event in events) + caplog.text + stdout + stderr
    assert FAKE_KEY not in output
    assert RAW_PROMPT not in output


@pytest.mark.parametrize("prefix", [(), (503,)])
def test_rate_limit_is_a_hard_stop(http, prefix, caplog):
    replies, requests = http
    for status in (*prefix, 429):
        replies.put((status, {"error": f"{FAKE_KEY} {RAW_PROMPT}"}, None))
    with pytest.raises(GeminiRateLimit, match="HTTP 429") as failure:
        GeminiAdapter().generate(RAW_PROMPT, timeout_seconds=2)
    assert [path for path, _, _ in requests] == paths(*GEMINI_MODELS[:len(prefix) + 1])
    assert failure.value.__context__ is None
    assert FAKE_KEY not in str(failure.value) + caplog.text
    assert RAW_PROMPT not in str(failure.value) + caplog.text


@pytest.mark.parametrize("stall", ["headers", "body"])
def test_timeout_falls_back(http, stall):
    replies, requests = http
    replies.put((200, response(), stall))
    replies.put((200, response(), None))
    result = GeminiAdapter().generate(RAW_PROMPT, timeout_seconds=0.9)
    assert result.usage == Usage(calls=2, input_tokens=None, output_tokens=None, cost_usd="unknown")
    assert [path for path, _, _ in requests] == paths(*GEMINI_MODELS[:2])


def test_all_models_share_one_deadline(http):
    replies, requests = http
    for _ in GEMINI_MODELS:
        replies.put((200, response(), "body"))
    start = monotonic()
    with pytest.raises(ProviderTimeout):
        GeminiAdapter().generate(RAW_PROMPT, timeout_seconds=0.6)
    assert monotonic() - start < 1.1
    assert [path for path, _, _ in requests] == paths(*GEMINI_MODELS)


@pytest.mark.parametrize(("statuses", "message"), [
    ((503, 503, 503), "HTTP 503"),
    ((500,), "HTTP 500"),
    ((403,), "HTTP 403"),
    ((302,), "HTTP 302"),
    ((200,), "invalid"),
])
def test_api_failures_have_safe_diagnostics(http, caplog, statuses, message):
    replies, requests = http
    for status in statuses:
        replies.put((status, {"candidates": f"{FAKE_KEY} {RAW_PROMPT}"}, None))
    with caplog.at_level(logging.DEBUG):
        try:
            GeminiAdapter().generate(RAW_PROMPT, timeout_seconds=2)
        except GeminiError:
            logging.getLogger(__name__).exception("Gemini call failed")
        else:
            pytest.fail("Expected a GeminiError")
    assert message in caplog.text
    assert FAKE_KEY not in caplog.text
    assert RAW_PROMPT not in caplog.text
    assert [path for path, _, _ in requests] == paths(*GEMINI_MODELS[:len(statuses)])


def test_missing_key_is_rejected_before_http(http, monkeypatch):
    _, requests = http
    monkeypatch.delenv("GEMINI_API_KEY")
    with pytest.raises(GeminiError, match="GEMINI_API_KEY"):
        GeminiAdapter().generate(RAW_PROMPT, timeout_seconds=2)
    assert requests == []


@pytest.mark.parametrize(("timeout", "error"), [(0, ProviderTimeout), (-1, ProviderTimeout),
                                                   (float("inf"), ValueError), (float("nan"), ValueError)])
def test_invalid_timeout_is_rejected_before_http(http, timeout, error):
    _, requests = http
    with pytest.raises(error):
        GeminiAdapter().generate(RAW_PROMPT, timeout_seconds=timeout)
    assert requests == []


def test_provider_patch_round_trip(http, tmp_path):
    replies, requests = http
    base = "def is_adult(age):\n    return age > 18\n"
    diff = (
        "--- a/eligibility.py\n"
        "+++ b/eligibility.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def is_adult(age):\n"
        "-    return age > 18\n"
        "+    return age >= 18\n"
    )
    (tmp_path / "eligibility.py").write_text(base)
    (tmp_path / "test_eligibility.py").write_text(
        "import unittest\n"
        "from eligibility import is_adult\n"
        "\n"
        "class EligibilityTest(unittest.TestCase):\n"
        "    def test_boundary(self):\n"
        "        self.assertTrue(is_adult(18))\n"
    )
    for value in (
        {"task_id": "t1", "dedupe_key": "test", "criteria": ["Cover the boundary"]},
        {"diff": diff, "changed_files": ["eligibility.py"]},
        {"verdict": "approved", "summary": "Boundary covered"},
    ):
        replies.put((200, response(json.dumps(value)), None))

    adapter: ProviderAdapter = GeminiAdapter()
    assert adapter.propose("planner", "add coverage", timeout_seconds=2).value == (
        Proposal("t1", "test", ("Cover the boundary",))
    )
    patch = adapter.implement("implementer", "t1", base, None, timeout_seconds=2).value
    assert patch == Patch(diff, ("eligibility.py",))

    subprocess.run(["git", "apply", "-"], input=patch.diff, text=True, cwd=tmp_path, check=True)
    assert (tmp_path / "eligibility.py").read_text() == base.replace(">", ">=")
    command = (sys.executable, "-m", "unittest", "test_eligibility")
    result = subprocess.run(command, cwd=tmp_path, check=True)
    verified_patch = replace(patch, test_results=(PatchTestReport(command, result.returncode),))
    assert adapter.review("reviewer", "t1", verified_patch, timeout_seconds=2).value == (
        Review("approved", "Boundary covered")
    )
    assert all(body["generationConfig"] == {"responseMimeType": "application/json"}
               for _, _, body in requests)
    review_prompt = requests[-1][2]["contents"][0]["parts"][0]["text"]
    assert json.loads(review_prompt.splitlines()[-1]) == {
        "agent_id": "reviewer",
        "task_id": "t1",
        "candidate": {
            "diff": diff,
            "changed_files": ["eligibility.py"],
            "test_results": [{"command": list(command), "exit_code": 0}],
        },
    }


def test_implement_rejects_provider_supplied_test_results(http):
    replies, _ = http
    value = {
        "diff": "",
        "changed_files": [],
        "test_results": [{"command": ["pytest"], "exit_code": 0}],
    }
    replies.put((200, response(json.dumps(value)), None))
    with pytest.raises(GeminiError, match="invalid operation result"):
        GeminiAdapter().implement("implementer", "t1", "original", None, timeout_seconds=2)


def test_invalid_typed_result_has_no_raw_validation_context(http):
    replies, _ = http
    replies.put((200, response(json.dumps({"verdict": RAW_PROMPT, "summary": FAKE_KEY})), None))
    with pytest.raises(GeminiError, match="invalid operation result") as failure:
        GeminiAdapter().review("reviewer", "t1", Patch("", ()), timeout_seconds=2)
    assert failure.value.__context__ is None


def test_live_sessions_isolate_review_and_record_successful_models(http, tmp_path):
    replies, requests = http
    criteria = ["Age 18 is eligible"]
    diff = "--- a/eligibility.py\n+++ b/eligibility.py\n@@ -1 +1 @@\n-> 18\n+>= 18\n"
    changed_files = ["eligibility.py"]
    thought = "private implementer thought"
    replies.put((200, response(json.dumps({
        "task_id": "fix-age", "dedupe_key": "age", "criteria": criteria,
    })), None))
    replies.put((503, {}, None))
    implementation = response(json.dumps({"diff": diff, "changed_files": changed_files}))
    implementation["candidates"][0]["content"]["parts"].insert(0, {"text": thought, "thought": True})
    replies.put((200, implementation, None))
    replies.put((200, response(json.dumps({
        "verdict": "approved", "summary": "Criteria met",
    })), None))

    config = load_policy().model_dump()
    config.update(mode="live", project_allowlist=(PROJECT,))
    policy = PolicyConfig.model_validate(config)
    store = EventStore(tmp_path / "live.db", lambda state, event: state)
    summary = run_live_sessions(store, policy)
    assert summary["mode"] == "live"
    assert summary["verdict"] == "approved"

    completed = [event for event in store.read(PROJECT) if event.type == EventType.TOOL_COMPLETED]
    assert [event.agent_id for event in completed] == ["live-planner", "live-implementer", "live-reviewer"]
    assert [event.payload["operation"] for event in completed] == ["propose", "implement", "review"]
    assert [event.payload["model"] for event in completed] == [
        GEMINI_MODELS[0], GEMINI_MODELS[1], GEMINI_MODELS[0],
    ]
    assert len({event.payload["session_ref"] for event in completed}) == 3
    assert all(event.payload["provider"] == "gemini" and event.mode == "live"
               and event.run_id == summary["run_id"] for event in completed)

    planner, implementer, retry, reviewer = [body for _, _, body in requests]
    assert implementer == retry
    assert len({body["systemInstruction"]["parts"][0]["text"]
                for body in (planner, implementer, reviewer)}) == 3
    assert len(reviewer["contents"]) == 1
    assert reviewer["contents"][0]["role"] == "user"
    review_text = reviewer["contents"][0]["parts"][0]["text"]
    handoff = json.loads(review_text.splitlines()[-1])
    assert handoff == {
        "candidate": {"diff": diff, "changed_files": changed_files, "test_results": []},
        "criteria": criteria,
    }
    evidence = completed[-1].payload
    assert evidence["input_fields"] == ["candidate", "criteria"]
    assert evidence["input_sha256"] == sha256(
        json.dumps(handoff, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    audit = "".join(event.model_dump_json() for event in store.read(PROJECT))
    assert all(value not in audit for value in (GOAL, diff, thought, FAKE_KEY, "Criteria met"))
    assert thought not in json.dumps(reviewer)


@pytest.mark.parametrize("verdict,recommend,daily_budget,expected_change", [
    ("changes_requested", True, 100, True),
    ("changes_requested", False, 100, False),
    ("approved", True, 100, False),
    ("changes_requested", True, 9, False),
])
def test_live_role_handoff_requires_negative_review_and_recommendation(
    http, tmp_path, verdict, recommend, daily_budget, expected_change,
):
    replies, requests = http
    proposal = {"task_id": "fix-age", "dedupe_key": "age", "criteria": ["Age 18 is eligible"]}
    patch = {"diff": "candidate diff", "changed_files": ["eligibility.py"]}
    revision = {"diff": "revised diff", "changed_files": ["eligibility.py"]}
    for value in (proposal, patch, {
        "verdict": verdict, "summary": "review finding", "recommend_planner": recommend,
    }):
        replies.put((200, response(json.dumps(value)), None))
    if expected_change:
        for value in (revision, {"verdict": "approved", "summary": "Fixed"}):
            replies.put((200, response(json.dumps(value)), None))

    config = load_policy().model_dump()
    config.update(mode="live", project_allowlist=(PROJECT,), max_daily_provider_calls=daily_budget)
    store = EventStore(tmp_path / "live.db", lambda state, event: state)
    summary = run_live_sessions(store, PolicyConfig.model_validate(config))
    events = store.read(PROJECT)
    changes = [event for event in events if event.type == EventType.AGENT_ROLE_CHANGED]
    assert len(changes) == int(expected_change)
    if not expected_change:
        assert summary["verdict"] == verdict
        assert len(requests) == 3
        return

    proposal_event = next(event for event in events if event.type == EventType.TASK_PROPOSED)
    initial_review, final_review = [
        event for event in events if event.type == EventType.TASK_REVIEW_COMPLETED
    ]
    discussion, nomination, decision, change = [
        event for event in events if event.source == "role_assignment"
    ]
    planner, original, _, revised, _ = [
        event for event in events if event.type == EventType.TOOL_COMPLETED
    ]
    assert (proposal_event.sequence < initial_review.sequence < discussion.sequence
            < nomination.sequence < decision.sequence < change.sequence < revised.sequence
            < final_review.sequence)
    assert all(event.task_id == proposal_event.task_id and event.run_id == summary["run_id"]
               for event in [discussion, nomination, decision, change, revised])
    assert nomination.agent_id == initial_review.agent_id == final_review.agent_id == "live-reviewer"
    assert nomination.payload["intent"] == "PROPOSE_ROLE"
    assert change.payload["evidence_refs"] == [initial_review.event_id]
    assert change.payload["from_agent_id"] == original.agent_id == "live-implementer"
    assert change.payload["to_agent_id"] == revised.agent_id == planner.agent_id == "live-planner"
    assert revised.payload["session_ref"] == planner.payload["session_ref"]
    assert revised.payload["session_ref"] != original.payload["session_ref"]
    assert summary["verdict"] == "approved"
    review_input = json.loads(requests[-1][2]["contents"][0]["parts"][0]["text"].splitlines()[-1])
    assert review_input == {
        "candidate": {**revision, "test_results": []}, "criteria": proposal["criteria"],
    }
    audit = "".join(event.model_dump_json() for event in events)
    assert "review finding" not in audit
    assert "revised diff" not in audit
