import json
from copy import deepcopy
from subprocess import CompletedProcess

import pytest

from scripts import validate_ac05


@pytest.fixture
def initial_run():
    scope = {"project_id": validate_ac05.PROJECT, "mode": "live", "correlation_id": "delivery"}
    summary = {**scope, "completed": ["task"], "discovered": 1, "head_sha": "abc"}
    evidence = {
        "events": [[validate_ac05.PROJECT, 1, "event-id", "integration.completed"]],
        "refs": ["refs/heads/main abc"],
        "commits": ["abc"],
        "integrations": [
            {**scope, "task_id": "task", "payload": {"decision": "approved", "head_sha": "abc"}},
        ],
        "provider_calls": [
            {**scope, "payload": {"provider": "gemini", "model": "test-model", "usage": {}}},
        ],
    }
    return summary, evidence


@pytest.mark.parametrize("changed", [None, "events", "refs", "commits", "integrations", "provider_calls"])
def test_evidence_is_compared_even_without_redelivery_summary(
    tmp_path, monkeypatch, initial_run, changed,
):
    summary, before = initial_run
    after = deepcopy(before)
    if changed is not None:
        after[changed].clear()
    results = iter([(0, json.dumps(summary)), (1, "invalid response")])
    snapshots = iter([before, after])

    def run(command, **kwargs):
        code, stdout = next(results)
        return CompletedProcess(command, code, stdout)

    monkeypatch.setattr(validate_ac05.subprocess, "run", run)
    monkeypatch.setattr(validate_ac05, "snapshot", lambda *_: next(snapshots))
    report = {}
    status, _ = validate_ac05.validate(tmp_path, tmp_path / "policy.toml", "delivery", report)

    assert status == ("FAIL" if changed is not None else "NOT_RUN")
    mismatches = {"summary"} if changed is None else {"summary", changed}
    assert {key for key, matching in report["matching"].items() if not matching} == mismatches
    assert json.loads((tmp_path / "redelivery.json").read_text()) == {
        "exit_code": 1, "summary": None,
    }


@pytest.mark.parametrize("missing", ["completed", "integrations", "provider_calls"])
def test_incomplete_initial_run_is_not_redelivered(tmp_path, monkeypatch, initial_run, missing):
    summary, evidence = initial_run
    if missing == "completed":
        summary["discovered"] = 2
    else:
        evidence[missing].clear()
    deliveries = iter([(0, summary)])
    monkeypatch.setattr(validate_ac05, "deliver", lambda *_: next(deliveries))
    monkeypatch.setattr(validate_ac05, "snapshot", lambda *_: evidence)

    status, _ = validate_ac05.validate(tmp_path, tmp_path / "policy.toml", "delivery", {})

    assert status == "NOT_RUN"


def test_missing_key_records_not_run(tmp_path, monkeypatch, capsys):
    policy = tmp_path / "policy.toml"
    policy.touch()
    output = tmp_path / "ac05"
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr("sys.argv", ["validate_ac05", "--policy", str(policy), "--output", str(output)])

    assert validate_ac05.main() == 2
    report = json.loads((output / "result.json").read_text())
    assert json.loads(capsys.readouterr().out) == report
    assert report["status"] == "NOT_RUN"
    assert report["reason"] == "GEMINI_API_KEY is unset or empty"
    assert not (output / "initial.json").exists()
