import json
import subprocess

import pytest

from backend import isolation_runner as runner


@pytest.mark.parametrize("mode, reason", [
    ("missing", "docker_cli_missing"),
    ("down", "rootless_docker_unavailable"),
    ("rootful", "docker_not_rootless"),
    ("launch_failed", "container_verifier_unavailable"),
    ("rootless", None),
])
def test_fixture_isolation_routes(monkeypatch, caplog, mode, reason):
    calls = []
    snapshot = ("canonical source", [("double", 3, 6)])

    def docker(command, timeout, *, input_text=None):
        calls.append(command)
        assert command[0] == "docker"
        if command[3] == "info":
            if mode == "missing":
                raise FileNotFoundError
            return subprocess.CompletedProcess(
                command, int(mode == "down"),
                '["name=rootless"]' if mode in {"rootless", "launch_failed"} else "[]",
                "diagnostic sentinel",
            )
        assert command[3] == "run"
        assert {
            "--network=none", "--read-only", "--user=65534:65534", "--cap-drop=ALL",
            "--security-opt=no-new-privileges", "--pull=never",
        } <= set(command)
        assert "--mount" not in command and "--privileged" not in command
        checker, data = input_text.splitlines()
        assert json.loads(checker) == runner.CHECKER.read_text()
        assert json.loads(data) == [snapshot[0], [["double", 3, 6]], True]
        return subprocess.CompletedProcess(
            command, 125 if mode == "launch_failed" else 0, "[]", "diagnostic sentinel",
        )

    monkeypatch.setattr(runner, "_docker", docker)
    with caplog.at_level("INFO"):
        report, failures = runner.verify_fixture(snapshot, 5, require_coverage=True)
    assert "diagnostic sentinel" not in caplog.text
    if reason is None:
        assert report.exit_code == 0 and failures == []
        assert "rootless_docker_confirmed" in caplog.text
    else:
        assert report.exit_code == 125
        assert failures == ["isolation_blocked", reason]
        assert f"BLOCKED reason={reason}" in caplog.text
    assert [command[3] for command in calls].count("run") == int(
        mode in {"rootless", "launch_failed"}
    )
