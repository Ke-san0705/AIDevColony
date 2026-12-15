"""Process tree ownership shared by the worker and CLI provider."""

import ctypes
import os
import signal
import subprocess
import sys
from dataclasses import dataclass
from time import monotonic, sleep
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from backend.windows_job import Job

_PR_SET_CHILD_SUBREAPER = 36
_POLL_SECONDS = 0.05


def _enable_child_subreaper() -> None:
    # On Linux, orphaned members of an owned group are reparented here so
    # the worker can waitpid them even when the group leader exits first.
    if sys.platform == "linux":
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.prctl(_PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0) != 0:
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error))


def spawn_owned(args, *, pass_fds=(), **kwargs):
    if sys.platform != "win32":
        _enable_child_subreaper()
        process = subprocess.Popen(args, start_new_session=True, pass_fds=pass_fds, **kwargs)
        return OwnedProcess(process, process.pid)

    from backend.windows_job import CREATE_SUSPENDED, Job

    # The lock stays with the worker. Closing its job kills the task on exit.
    job = Job()
    try:
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | CREATE_SUSPENDED
        process = subprocess.Popen(args, creationflags=flags, **kwargs)
        try:
            job.attach(process)
        except BaseException:
            with process:
                process.kill()
            raise
        return OwnedProcess(process, job)
    except BaseException:
        job.close()
        raise


@dataclass
class OwnedProcess:
    process: subprocess.Popen
    process_group: "int | Job"

    def signal_group(self, sig: int) -> bool:
        if not isinstance(self.process_group, int):
            self.process_group.stop()
            return True
        try:
            os.killpg(self.process_group, sig)
        except ProcessLookupError:
            return False
        return True

    def group_reaped(self) -> bool:
        if self.process.poll() is None:
            return False
        if not isinstance(self.process_group, int):
            return self.process_group.finished()
        # Popen has waited for the leader. Only now reap adopted descendants
        # from this group, without consuming another Popen's exit status.
        try:
            while os.waitpid(-self.process_group, os.WNOHANG)[0]:
                pass
        except ChildProcessError:
            pass
        return not self.signal_group(0)


def reclaim_groups(owned: tuple[OwnedProcess, ...], term_grace: float) -> None:
    pending = [child for child in owned if not child.group_reaped()]
    for child in pending:
        child.signal_group(signal.SIGTERM)
    deadline = monotonic() + term_grace
    while pending and monotonic() < deadline:
        pending = [child for child in pending if not child.group_reaped()]
        if pending:
            sleep(min(_POLL_SECONDS, max(0, deadline - monotonic())))
    for child in pending:
        if isinstance(child.process_group, int) and not child.group_reaped() and child.signal_group(signal.SIGKILL):
            print(f"worker: escalated owned process group {child.process_group} to SIGKILL", file=sys.stderr)
    while pending:
        pending = [child for child in pending if not child.group_reaped()]
        if pending:
            sleep(_POLL_SECONDS)
