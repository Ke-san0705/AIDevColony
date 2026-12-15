"""Exercise Windows branches without installed provider CLIs or Windows APIs."""

import errno
import os
import sys
from time import monotonic
from unittest.mock import MagicMock, Mock, call

import pytest

from backend import cli_adapter as cli
from backend import file_lock, isolation_runner, owned_process, windows_job
from backend.bridge_adapter import BridgeError, PatchValue, validate_patch


@pytest.fixture
def windows(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")


def test_windows_job_owns_descendants_after_leader_exit(windows, monkeypatch):
    kernel = MagicMock()
    kernel.CreateJobObjectW.return_value = 456
    kernel.AssignProcessToJobObject.return_value = True
    counts = iter([1, 0])

    def query(handle, kind, info, size, returned):
        info._obj.active = next(counts)
        return True

    kernel.QueryInformationJobObject.side_effect = query
    kernel.NtResumeProcess.return_value = 0
    monkeypatch.setattr(windows_job.c, "WinDLL", lambda *a, **kw: kernel, raising=False)
    popen = MagicMock()
    popen.return_value._handle = 123
    popen.return_value.poll.return_value = 0
    monkeypatch.setattr(owned_process.subprocess, "Popen", popen)
    monkeypatch.setattr(owned_process.subprocess, "CREATE_NEW_PROCESS_GROUP", 512, raising=False)
    child = owned_process.spawn_owned(["fake"], pass_fds=(5,))
    popen.assert_called_once_with(["fake"], creationflags=516)
    assert kernel.SetInformationJobObject.call_args.args[2]._obj.flags == 0x2000
    kernel.assert_has_calls([call.AssignProcessToJobObject(456, 123), call.NtResumeProcess(123)])
    owned_process.reclaim_groups((child,), 0)
    kernel.TerminateJobObject.assert_called_once_with(456, 1)
    kernel.CloseHandle.assert_called_once_with(456)


def test_failed_job_assignment_kills_suspended_process(windows, monkeypatch):
    job = Mock()
    job.attach.side_effect = OSError
    monkeypatch.setattr(windows_job, "Job", lambda: job)
    process = MagicMock()
    monkeypatch.setattr(owned_process.subprocess, "Popen", Mock(return_value=process))
    monkeypatch.setattr(owned_process.subprocess, "CREATE_NEW_PROCESS_GROUP", 512, raising=False)
    with pytest.raises(OSError):
        owned_process.spawn_owned(["fake"])
    process.kill.assert_called_once()
    job.close.assert_called_once()


def test_windows_lock_contention(windows, tmp_path, monkeypatch):
    crt = Mock(LK_NBLCK=2)
    crt.locking.side_effect = OSError(errno.EACCES, "busy")
    monkeypatch.setitem(sys.modules, "msvcrt", crt)
    with (tmp_path / "lock").open("ab") as lock:
        with pytest.raises(BlockingIOError):
            file_lock.exclusive(lock)
        crt.locking.assert_called_once_with(lock.fileno(), 2, 1)


def test_windows_isolation_blocked(windows, monkeypatch):
    docker = Mock()
    monkeypatch.setattr(isolation_runner, "_docker", docker)
    report, failures = isolation_runner.verify_fixture(("", []), 1, require_coverage=True)
    assert report.exit_code == 125
    assert failures == [isolation_runner.BLOCKED, "isolation_unavailable_on_platform"]
    docker.assert_not_called()


def test_windows_cli_search_and_stdin(windows, tmp_path, monkeypatch):
    folder = tmp_path / "CLI tools"
    folder.mkdir()
    for ext in (".exe", ".cmd", ".bat"):
        (folder / ("claude" + ext)).touch()
    monkeypatch.setenv("PATHEXT", ".BAT;.EXE;.CMD")
    monkeypatch.setenv("PATH", "." + os.pathsep + str(folder))
    monkeypatch.setenv("OPENAI_API_KEY", "sentinel")
    assert cli._find_binary("claude", str(folder)) == str(folder / "claude.exe")
    monkeypatch.setenv("PATHEXT", ".CMD;.EXE")
    spawn = MagicMock()
    monkeypatch.setattr(cli, "spawn_owned", spawn)
    adapter = cli.CliAdapter(allowed_paths=())
    exchange = Mock(return_value=b"")
    monkeypatch.setattr(adapter, "_exchange", exchange)
    prompt = b"& echo %PATH% | more"
    adapter._run(cli.FLAGS, monotonic() + 2, prompt)
    args, kwargs = spawn.call_args
    assert args == ([str(folder / "claude.cmd"), *cli.FLAGS],)
    assert not kwargs.get("shell") and "OPENAI_API_KEY" not in kwargs["env"]
    assert exchange.call_args.args[1] == prompt
    with pytest.raises(cli.CliError, match="cli_launch_failed"):
        adapter._run(("&",), monotonic() + 2)
    spawn.assert_called_once()


def test_crlf_does_not_bypass_patch_validation():
    path = "dir/file.py"
    diff = "--- a/dir/file.py\r\n+++ b/dir/file.py\n@@ -1 +1 @@\r\n-before\r\n+after\r\n"
    validate_patch(PatchValue(diff=diff, changed_files=[path]), (path,))
    for bad in (diff.replace("b/dir/", "b/../"), diff.replace("+after", "after"),
                diff.replace("dir/", "dir\\"), diff + "extra\r\n"):
        with pytest.raises(BridgeError):
            validate_patch(PatchValue(diff=bad, changed_files=[path]), (path,))
