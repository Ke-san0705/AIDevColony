"""Only an executable fixture is used, including for auth checks."""

import os
import sys
from contextlib import contextmanager

import pytest

from backend import discovery
from backend.cli_adapter import CLI, CODEX, FIXTURE, CliAdapter, CliError, CodexCliAdapter
from backend.event_store import EventStore
from backend.execution_control import ExecutionStopped
from backend.provider import Patch, ProviderTimeout, Usage
from backend.tick import reduce_tick
from test_discovery import ScriptedGemini, docker_cli_for_discovery_tests, events_for, live_policy


@pytest.fixture(params=[CliAdapter, CodexCliAdapter])
def adapter(request):
    return request.param


@pytest.fixture
def fake(tmp_path, monkeypatch, adapter):
    binary = tmp_path / adapter.binary
    binary.write_text(f"#!{sys.executable}\n" + """
import json, os, signal, sys, time
from pathlib import Path
root = Path(__file__).parent
mode = (root / 'mode').read_text()
assert not {'ANTHROPIC_API_KEY', 'GEMINI_API_KEY', 'CLAUDE_CODE_OAUTH_TOKEN'} & os.environ.keys()
assert not {'OPENAI_API_KEY', 'CODEX_API_KEY', 'CODEX_HOME'} & os.environ.keys()
codex = Path(__file__).name == 'codex'
if sys.argv[1:] == ['--version']:
    print('codex-cli 0.177.4' if codex else '1.2.3 (Claude Code)')
    sys.exit()
if sys.argv[1:] == ['login', 'status']:
    assert codex
    print({'logout':'Not logged in', 'key':'API key configured - masked',
           'unknown':'unexpected'}.get(mode, 'Logged in using ChatGPT'), file=sys.stderr)
    sys.exit(int(mode == 'logout'))
if sys.argv[1:] == ['auth', 'status', '--json']:
    print(json.dumps(dict(loggedIn=mode != 'logout',
                          authMethod='api_key' if mode == 'key' else 'claude.ai')))
    sys.exit(int(mode == 'logout'))
if codex:
    assert sys.argv[1:] == ['exec', '--sandbox', 'read-only', '--json', '--ephemeral',
                            '--ignore-user-config', '--ignore-rules', '-c', 'approval_policy="never"',
                            '-c', 'forced_login_method="chatgpt"', '-c', 'project_doc_max_bytes=0', '-']
else:
    assert sys.argv[1:4] == ['-p', '--output-format', 'json']
    assert '--restricted' in sys.argv and '--tools=' in sys.argv and '--strict-mcp-config' in sys.argv
    assert sys.argv[sys.argv.index('--permission-mode')+1] == 'dontAsk'
assert 'private-task' not in str(sys.argv)
request = json.load(sys.stdin)
assert request['operation'] == 'review'
(root / 'cwd').write_text(os.getcwd())
if mode == 'timeout':
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    (root / 'pid').write_text(str(os.getpid()))
    time.sleep(30)
if mode == 'exit':
    sys.exit(4)
if mode == 'oversize':
    print('x' * 200000)
    sys.exit()
if mode == 'bad':
    print('broken')
    sys.exit()
body = {k:request[k] for k in ('request_id', 'idempotency_key', 'provider')}
body['value'] = dict(verdict='approved', summary='ok')
if mode == 'secret':
    body['value']['summary'] = 'Bearer ' + 'dummy'
if mode in ('provider', 'request_id', 'idempotency_key', 'extra'):
    body[mode] = 'incorrect'
if codex:
    print(json.dumps(dict(type='thread.started', thread_id='review-session')))
    if mode in ('failed', 'error'):
        print(json.dumps(dict(type='error')))
    if mode == 'failed':
        print(json.dumps(dict(type='turn.failed')))
        sys.exit(1)
    for text in ['intermediate', json.dumps(body)]:
        print(json.dumps(dict(type='item.completed', item=dict(type='agent_message', text=text))))
    if mode != 'partial':
        print(json.dumps(dict(type='turn.completed', usage=dict(input_tokens=3, output_tokens=2))))
    sys.exit()
print(json.dumps(dict(is_error=False, subtype='success', session_id='review-session',
                      result=json.dumps(body), usage=dict(input_tokens=3, output_tokens=2))))
""")
    binary.chmod(0o700)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    for name in ("OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_HOME",
                 "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN"):
        monkeypatch.setenv(name, "dummy")
    mode = tmp_path / "mode"
    mode.write_text("ok")
    return mode


def review(adapter, seconds=2, **options):
    return adapter(allowed_paths=(), **options).review(
        "reviewer", "private-task", Patch("", ()), timeout_seconds=seconds,
    )


def test_review(adapter, fake):
    result = review(adapter)
    assert result.provider == adapter.provider and result.session_ref == "review-session"
    assert result.usage == Usage(1, 3, 2, "unknown")
    assert result.value.verdict == "approved"
    assert fake.with_name("cwd").read_text() == str(FIXTURE)


@pytest.mark.parametrize("mode,reason", [
    ("logout", "cli_not_logged_in"), ("key", "cli_subscription_required"),
    ("exit", "cli_nonzero_exit"), ("bad", "cli_invalid_json"), ("oversize", "cli_invalid_output"),
    *((mode, "cli_invalid_result") for mode in
      ("secret", "extra", "provider", "request_id", "idempotency_key")),
])
def test_rejected(adapter, fake, mode, reason):
    fake.write_text(mode)
    if adapter.provider == CODEX:
        reason = {"key": "cli_api_key", "bad": "cli_invalid_jsonl"}.get(mode, reason)
    with pytest.raises(CliError, match=f"^{reason}$"):
        review(adapter)


def test_missing(adapter, tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(CliError, match="cli_missing"):
        review(adapter)


@pytest.mark.parametrize("stop", [False, True])
def test_reap(adapter, fake, stop):
    fake.write_text("timeout")
    pid = fake.with_name("pid")

    @contextmanager
    def guard():
        if stop and pid.exists():
            raise ExecutionStopped("stopped")
        yield

    with pytest.raises(ExecutionStopped if stop else ProviderTimeout):
        review(adapter, 0.8, guard=guard)
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid.read_text()), 0)


def test_discovery(adapter, fake, tmp_path, monkeypatch, live_policy):
    monkeypatch.setattr(discovery, "GeminiAdapter", ScriptedGemini)
    config = tmp_path / "providers.toml"
    config.write_text(f'reviewer = "{adapter.provider}"')
    adapters = discovery.DiscoveryAdapters.load(config, None)
    assert adapters.planner == adapters.implementer == "gemini"
    db = tmp_path / "run.db"
    result = discovery.run_discovery(EventStore(db, reduce_tick), live_policy, tmp_path / "evidence",
                                     adapters=adapters, delivery_id="mixed")
    assert len(result["completed"]) == 2
    records = [p for _, _, p in events_for(db, "mixed") if p.get("provider") == adapter.provider]
    assert records[0]["status"] == "logged_in"
    assert records[0]["verified_version"] is (adapter is CodexCliAdapter)
    assert sum(p.get("session_ref") == "review-session" for p in records) >= 2


@pytest.mark.parametrize("state", ["STOPPED", "PAUSED"])
def test_no_launch_when_inactive(adapter, fake, tmp_path, live_policy, state, monkeypatch):
    store = EventStore(tmp_path / "run.db", reduce_tick)
    store.create_project(discovery.PROJECT, repo_ref=discovery.REPOSITORY, goal=discovery.GOAL,
                         default_branch=discovery.BRANCH, state=discovery.OrganizationState(state))
    monkeypatch.setattr(CliAdapter, "_run", lambda *args: pytest.fail("unexpected launch"))
    result = discovery.run_discovery(store, live_policy, tmp_path / "evidence",
                                     adapters=discovery.DiscoveryAdapters(reviewer=adapter.provider))
    assert result["status"] == "waiting"


def test_login_guidance(adapter, fake, tmp_path, live_policy, capsys):
    fake.write_text("logout")
    result = discovery.run_discovery(EventStore(tmp_path / "run.db", reduce_tick), live_policy,
                                     tmp_path / "evidence", adapters=discovery.DiscoveryAdapters(reviewer=adapter.provider))
    assert result["reason"] == "cli_not_logged_in"
    command = "codex login" if adapter.provider == CODEX else "claude auth login"
    assert command in capsys.readouterr().err


@pytest.mark.parametrize("adapter", [CodexCliAdapter])
@pytest.mark.parametrize("mode,reason", [
    ("error", "cli_execution_failed"),
    ("failed", "cli_turn_failed"), ("partial", "cli_invalid_jsonl"), ("unknown", "cli_status_failed"),
])
def test_codex_failure(adapter, fake, mode, reason):
    fake.write_text(mode)
    with pytest.raises(CliError, match=f"^{reason}$"):
        review(adapter)
