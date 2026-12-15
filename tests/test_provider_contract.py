"""Synthetic transport snapshots. Never launch an AI process or open a connection."""
import json
from dataclasses import asdict, replace
from pathlib import Path
from unittest.mock import Mock

import pytest

from backend.bridge_adapter import BridgeError, ReviewValue, validate_result
from backend.cli_adapter import CliAdapter, CodexCliAdapter
from backend.discovery import DiscoveryAdapters
from backend.gemini_adapter import _Response
from backend.mock_adapter import MockAdapter
from backend.provider import Patch, Usage
from backend.provider_registry import BRIDGE_PROVIDERS, CLI, CODEX, REGISTRY
from backend.wizard import Assignment, Wizard, detect_reviewers

ROOT = Path(__file__).parent / "fixtures" / "providers"


def snapshot(provider):
    return json.loads((ROOT / f"{provider}.json").read_text())


def test_registry_coverage_and_in_process_mock():
    assert {path.stem for path in ROOT.glob("*.json*")} == set(REGISTRY)
    result = MockAdapter().propose("planner", "bug", timeout_seconds=1)
    assert json.loads(json.dumps(asdict(result))) == snapshot("mock")


@pytest.mark.parametrize("adapter", [CliAdapter, CodexCliAdapter])
@pytest.mark.parametrize("missing", [False, True])
def test_cli_transport(adapter, missing, monkeypatch):
    if adapter is CodexCliAdapter:
        rows = [json.loads(line) for line in (ROOT / "codex-cli.jsonl").read_text().splitlines()]
        auth = b"Logged in using ChatGPT"
        session = "thread_id"
    else:
        rows = [snapshot(CLI)]
        auth = b'{"loggedIn":true,"authMethod":"claude.ai","future":1}'
        session = "session_id"
    for row in rows:
        row["future"] = True
    rows[-1]["usage"]["future"] = 123
    if missing:
        del rows[0][session], rows[-1]["usage"]
    output = "\n".join(map(json.dumps, rows)).encode()
    monkeypatch.setattr("backend.cli_adapter.uuid4", lambda: "00000000-0000-4000-8000-000000000001")
    monkeypatch.setattr(adapter, "_run", Mock(side_effect=[(0, auth), (0, output)]))
    result = adapter(allowed_paths=()).review("reviewer", "sample", Patch("", ()), timeout_seconds=2)
    assert result.value.verdict == "approved"
    assert result.session_ref == (None if missing else "synthetic")
    assert result.usage == Usage(1, None if missing else 7, None if missing else 2, "unknown")


@pytest.mark.parametrize("provider", BRIDGE_PROVIDERS)
def test_bridge_transport_and_strict_value(provider):
    data = snapshot(provider)
    request = dict(data, created_at="2026-01-01T00:00:00Z")

    def parse():
        return validate_result(json.dumps(data).encode(), request, ReviewValue, ())

    original = parse()
    data["future"] = data["usage"]["future"] = True
    assert parse() == original
    assert b"future" not in parse().transport_bytes()
    del data["usage"], data["session_ref"]
    result = parse()
    assert result.session_ref is None and result.usage.input_tokens is None
    assert result.usage.calls == 1 and result.usage.cost == "unknown"
    data["value"]["future"] = True
    with pytest.raises(BridgeError):
        parse()
    del data["value"]["future"], data["request_id"]
    with pytest.raises(BridgeError):
        parse()


def test_api_transport():
    data = snapshot("gemini")
    original = _Response.model_validate(data)
    data["future"] = data["candidates"][0]["future"] = data["usageMetadata"]["future"] = True
    assert _Response.model_validate(data) == original
    del data["usageMetadata"]
    parsed = _Response.model_validate(data)
    assert parsed.candidates == original.candidates and parsed.usageMetadata.promptTokenCount is None


@pytest.mark.parametrize("version,warning", [("0.177.4", False), ("0.177.40", True), (None, True)])
def test_detect_warns_but_auth_decides(monkeypatch, version, warning):
    monkeypatch.setattr(CliAdapter, "version", lambda self: version)
    monkeypatch.setattr(CliAdapter, "_run", Mock(return_value=(0, b"Logged in using ChatGPT")))
    results = {item["provider"]: item for item in detect_reviewers()}
    assert results[CODEX]["status"] == "ready"
    assert bool(results[CODEX]["warning"]) == warning
    assert results[CLI]["status"] != "ready"


def test_lifecycle(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(CliAdapter, "_run", Mock(side_effect=AssertionError("unexpected CLI")))
    wizard = Wizard(tmp_path / "db")
    wizard.path.parent.mkdir(exist_ok=True)
    assignment = Assignment(reviewer=CODEX)
    wizard.path.write_text(assignment.model_dump_json())
    config = tmp_path / "providers.toml"
    config.write_text('reviewer = "codex-cli"')
    deprecated = replace(REGISTRY[CODEX], state="deprecated", successor=CLI)
    monkeypatch.setitem(REGISTRY, CODEX, deprecated)
    assert DiscoveryAdapters.load(config, None).reviewer == CODEX
    assert CLI in caplog.text and CLI in wizard.settings()["warning"]
    monkeypatch.setitem(REGISTRY, CODEX, replace(deprecated, state="removed"))
    with pytest.raises(ValueError, match=CLI):
        DiscoveryAdapters.load(config, None, reviewer=CLI)
    assert wizard.run(assignment)["status"] == "removed"
    assert wizard.saved() == CODEX and CLI in wizard.settings()["warning"]
