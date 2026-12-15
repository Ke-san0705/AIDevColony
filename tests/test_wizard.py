import json
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from backend.cli_adapter import CLI, CODEX, CliAdapter, CliError
from backend.demo import IMPLEMENTER, PROJECT, seed_demo
from backend.events import EventType
from backend.policy import load_policy
from backend.tick import tick
from backend.wizard import Assignment, Wizard, inspect


@pytest.fixture
def wizard(tmp_path, monkeypatch):
    def forbid(*args, **kwargs):
        pytest.fail("unexpected CLI launch")

    monkeypatch.setattr("backend.cli_adapter.spawn_owned", forbid)
    monkeypatch.setattr("backend.isolation_runner._docker", Mock(side_effect=FileNotFoundError))
    service = Wizard(tmp_path / "db")
    policy = load_policy()
    seed_demo(service.store, policy, "coverage")
    tick(service.store, PROJECT, IMPLEMENTER, policy)
    return service


@pytest.mark.parametrize("provider,output,status", [
    (CODEX, None, "missing"),
    (CODEX, b"Not logged in", "logout"),
    (CODEX, b"Logged in using API key private", "key"),
    (CLI, b'{"loggedIn":true,"authMethod":"api_key"}', "key"),
    (CLI, b'{"loggedIn":true,"authMethod":"unknown"}', "unconfirmed"),
    (CLI, b'{"loggedIn":false}', "logout"),
])
def test_blocked(wizard, monkeypatch, provider, output, status):
    run = Mock(side_effect=CliError("cli_missing") if output is None else None,
               return_value=(0, output))
    monkeypatch.setattr(CliAdapter, "_run", run)
    assert inspect(provider) == dict(provider=provider, status=status, version=None)
    assert wizard.run(Assignment(reviewer=provider)) == {"status": status}
    assert wizard.saved() is None
    assert all(e.mode == "demo" for e in wizard.store.read(PROJECT))
    assert run.call_count == 3


@pytest.mark.parametrize("level", ["L1", "L2"])
@pytest.mark.parametrize("provider", [CLI, CODEX])
@pytest.mark.parametrize("outcome", ["approved", "changes_requested", "limit", "key"])
def test_practice(wizard, monkeypatch, provider, outcome, level):
    if level == "L2":
        monkeypatch.setattr("backend.isolation_runner._docker", Mock(side_effect=[
            Mock(returncode=0, stdout='["name=rootless"]'), Mock(returncode=0, stdout="[]"),
        ]))
        monkeypatch.setattr("backend.wizard.verify_example", Mock(side_effect=AssertionError))
    calls = []

    def fake(self, args, end, data=b"", **kwargs):
        assert self.provider == provider
        calls.append(args[0])
        if args == ("--version",):
            return 0, b"codex-cli 1.2.3" if provider == CODEX else b"1.2.3 (Claude Code)"
        if args[0] in ("login", "auth"):
            if outcome == "key" and len(calls) == 4:
                return 0, (b"API key private" if provider == CODEX else
                           b'{"loggedIn":true,"apiKeySource":"environment"}')
            return 0, (b"Logged in using ChatGPT" if provider == CODEX else
                       b'{"loggedIn":true,"authMethod":"claude.ai"}')
        if outcome == "limit":
            return 1, (b'{"type":"turn.failed","error":{"message":"Usage limit reached"}}'
                       if provider == CODEX else b'{"is_error":true,"result":"hit your limit"}')
        prompt = json.loads(data)
        assert prompt["operation"] == "review" and "age >= 18" in prompt["payload"]["diff"]
        body = {key: prompt[key] for key in ("request_id", "idempotency_key", "provider")}
        body["value"] = dict(verdict=outcome, summary="private", recommend_planner=False)
        message = json.dumps(body)
        if provider == CLI:
            return 0, json.dumps(dict(is_error=False, subtype="success", result=message,
                                      session_id="private")).encode()
        return 0, "\n".join(map(json.dumps, [
            dict(type="thread.started", thread_id="private"),
            dict(type="item.completed", item=dict(type="agent_message", text=message)),
            dict(type="turn.completed", usage={}),
        ])).encode()

    monkeypatch.setattr(CliAdapter, "_run", fake)
    assert inspect(provider) == dict(provider=provider, version="1.2.3", status="ready")
    result = wizard.run(Assignment(reviewer=provider))
    assert result["status"] == ("rejected" if outcome == "changes_requested" else outcome)
    check = next(e for e in wizard.store.read(PROJECT)
                 if e.type == EventType.VERIFICATION_COMPLETED and e.task_id.startswith("practice-"))
    assert check.payload["level"] == level
    assert check.payload["reason"] == ("docker_cli_missing" if level == "L1" else "rootless_docker_confirmed")
    assert len(calls) == (4 if outcome == "key" else 5)
    assert Wizard(wizard.store.path).saved() == provider
    assert json.loads(wizard.path.read_text()) == {"config_version": 1, "reviewer": provider}
    events = [event for event in wizard.store.read(PROJECT) if event.mode == "live"]
    assert "private" not in str(events)
    assert all(event.agent_id == provider for event in events)
    if outcome == "key":
        assert not events
    else:
        assert events[-1].payload["status"] == "idle"
    assert not any(e.type == EventType.INTEGRATION_COMPLETED for e in events)


def test_only_reviewer_can_be_configured(wizard):
    with pytest.raises(ValidationError):
        Assignment(reviewer=CODEX, implementer=CLI)
    wizard.path.parent.mkdir()
    wizard.path.write_text('{"reviewer":"unknown"}')
    assert wizard.saved() is None


def test_zero_exit_limit(monkeypatch):
    adapter = CliAdapter(allowed_paths=())
    monkeypatch.setattr(adapter, "_run", Mock(return_value=(0, b'{"is_error":true,"result":"rate_limit"}')))
    with pytest.raises(CliError, match="cli_limit"):
        adapter._execute(1, b"")


def test_failed_verification_prevents_review(wizard, monkeypatch):
    monkeypatch.setattr("backend.wizard.verify_example", lambda root, source: False)
    monkeypatch.setattr(CliAdapter, "detect", lambda self, timeout: None)
    assert wizard.run(Assignment(reviewer=CLI)) == {"status": "failed"}
    verification = list(wizard.store.read(PROJECT))[-1]
    assert verification.type == EventType.VERIFICATION_COMPLETED
    assert verification.payload["passed"] is False


@pytest.mark.parametrize("code,output,level", [(1, '["is_adult"]', "L2"), (0, "invalid", None)])
def test_practice_never_retries_failed_or_invalid_checks(wizard, monkeypatch, code, output, level):
    monkeypatch.setattr(CliAdapter, "detect", lambda self, timeout: None)
    monkeypatch.setattr("backend.isolation_runner._docker", Mock(side_effect=[
        Mock(returncode=0, stdout='["name=rootless"]'), Mock(returncode=code, stdout=output),
    ]))
    local = Mock()
    monkeypatch.setattr("backend.wizard.verify_example", local)
    assert wizard.run(Assignment(reviewer=CLI)) == {"status": "failed"}
    local.assert_not_called()
    verification = list(wizard.store.read(PROJECT))[-1]
    assert verification.type == EventType.VERIFICATION_COMPLETED
    assert verification.payload["level"] == level
    assert verification.payload["passed"] is False
