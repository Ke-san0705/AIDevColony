"""POSIX process group ownership shared by the worker and CLI provider."""

import ctypes
import os
import signal
import subprocess
import sys
from dataclasses import dataclass
from time import monotonic, sleep

_PR_SET_CHILD_SUBREAPER = 36
_POLL_SECONDS = 0.05


def enable_child_subreaper() -> None:
    # On Linux, orphaned members of an owned group are reparented here so
    # the worker can waitpid them even when the group leader exits first.
    if sys.platform == "linux":
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.prctl(_PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0) != 0:
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error))


@dataclass
class OwnedProcess:
    process: subprocess.Popen
    process_group: int

    def signal_group(self, sig: int) -> bool:
        try:
            os.killpg(self.process_group, sig)
        except ProcessLookupError:
            return False
        return True

    def group_reaped(self) -> bool:
        if self.process.poll() is None:
            return False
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
        if not child.group_reaped() and child.signal_group(signal.SIGKILL):
            print(f"worker: escalated owned process group {child.process_group} to SIGKILL", file=sys.stderr)
    while pending:
        pending = [child for child in pending if not child.group_reaped()]
        if pending:
            sleep(_POLL_SECONDS)
