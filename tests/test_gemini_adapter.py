"""Exercise the Gemini adapter against scripted HTTP responses on loopback."""

from dataclasses import replace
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

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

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
