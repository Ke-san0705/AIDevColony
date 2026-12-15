"""Run the trusted fixture verifier on a local rootless Docker daemon."""

import json
import logging
import os
import subprocess
import sys
from pathlib import Path
from time import monotonic
from uuid import uuid4

from backend.provider import TestReport

IMAGE = (
    "python:3.12-slim-bookworm"
    "@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64"
)
BLOCKED = "isolation_blocked"
TEST_TIMEOUT_SECONDS = 5
LOG = logging.getLogger(__name__)
CHECKER = Path(__file__).with_name("fixture_checks.py")
# The first line is the trusted script. The checker reads the snapshot from
# the remaining stdin as before, without mounting any host files.
ENTRYPOINT = (
    "/usr/bin/env", "-i", "PATH=/usr/local/bin:/usr/bin:/bin",
    "/usr/bin/timeout", "--signal=KILL", str(TEST_TIMEOUT_SECONDS),
    "python", "-I", "-S", "-B", "-c",
    "import json, sys; exec(compile(json.loads(sys.stdin.readline()), sys.argv[0], 'exec'))",
    CHECKER.name,
)
RUN_OPTIONS = (
    "--rm", "-i", "--pull=never", "--network=none", "--read-only", "--cap-drop=ALL",
    "--security-opt=no-new-privileges", "--user=65534:65534", "--pids-limit=32",
    "--memory=128m", "--cpus=1", "--log-driver=none", "--entrypoint", ENTRYPOINT[0],
)


def _docker(
    command: tuple[str, ...], timeout: float, *, input_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command, input=input_text, stdin=subprocess.DEVNULL if input_text is None else None,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env={"PATH": os.environ.get("PATH", os.defpath), "HOME": "/dev/null"},
        cwd="/", timeout=timeout, close_fds=True,
    )


def _blocked(
    reason: str, command: tuple[str, ...] = ("docker", "info"),
) -> tuple[TestReport, list[str]]:
    LOG.warning("Fixture verification BLOCKED reason=%s", reason)
    return TestReport(command, 125), [BLOCKED, reason]


def verify_fixture(
    snapshot: tuple[str, list], timeout: float, *, require_coverage: bool,
) -> tuple[TestReport, list[str]]:
    if sys.platform != "linux":
        return _blocked("isolation_unavailable_on_platform")
    deadline = monotonic() + min(timeout, TEST_TIMEOUT_SECONDS)
    # Support the standard rootless socket and the managed local socket used
    # by Cloud. Explicit endpoints avoid saved contexts and remote daemons.
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
    reason = "rootless_docker_unavailable"
    for socket in dict.fromkeys((runtime / "docker.sock", Path("/var/run/docker.sock"))):
        docker = ("docker", "--host", f"unix://{socket}")
        try:
            info = _docker(
                (*docker, "info", "--format", "{{json .SecurityOptions}}"),
                max(0, deadline - monotonic()),
            )
        except FileNotFoundError:
            return _blocked("docker_cli_missing")
        except (OSError, subprocess.TimeoutExpired):
            continue
        if info.returncode == 0:
            try:
                options = json.loads(info.stdout)
            except ValueError:
                continue
            if isinstance(options, list) and "name=rootless" in options:
                break
            reason = "docker_not_rootless"
    else:
        return _blocked(reason)

    command = ("docker", "run", *RUN_OPTIONS, IMAGE, *ENTRYPOINT[1:])
    name = f"adc-verifier-{uuid4().hex}"
    try:
        payload = json.dumps(CHECKER.read_text(encoding="utf-8")) + "\n"
        payload += json.dumps((*snapshot, require_coverage))
        LOG.info("Fixture verification route=container reason=rootless_docker_confirmed")
        result = _docker(
            (*docker, "run", "--name", name, *command[2:]),
            max(0, deadline - monotonic()), input_text=payload,
        )
    except OSError:
        return _blocked("container_launch_failed", command)
    except subprocess.TimeoutExpired:
        try:
            _docker((*docker, "rm", "-f", name), 2)
        except (OSError, subprocess.TimeoutExpired):
            LOG.warning("Fixture verification container cleanup could not be confirmed")
        return TestReport(command, 124), ["test_timeout"]
    if result.returncode not in (0, 1):
        return _blocked("container_verifier_unavailable", command)
    try:
        failures = json.loads(result.stdout)
    except ValueError:
        return _blocked("container_verifier_invalid_report", command)
    if (
        not isinstance(failures, list)
        or not all(isinstance(item, str) for item in failures)
        or bool(failures) != bool(result.returncode)
    ):
        return _blocked("container_verifier_invalid_report", command)
    return TestReport(command, result.returncode), failures
