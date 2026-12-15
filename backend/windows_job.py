"""One non-inheritable Windows job per owned subprocess."""

import ctypes as c
from ctypes.wintypes import BOOL, DWORD, HANDLE

CREATE_SUSPENDED = 0x4
KILL_ON_JOB_CLOSE = 0x2000
BASIC_ACCOUNTING = 1
EXTENDED_LIMIT = 9


class Limits(c.Structure):
    # JOBOBJECT_EXTENDED_LIMIT_INFORMATION, including the basic limits.
    _fields_ = [
        ("times", c.c_int64 * 2), ("flags", DWORD),
        ("working_set", c.c_size_t * 2), ("active_limit", DWORD),
        ("affinity", c.c_size_t), ("priority", DWORD), ("scheduling", DWORD),
        ("io", c.c_uint64 * 6), ("memory", c.c_size_t * 4),
    ]


class Accounting(c.Structure):
    _fields_ = [
        ("times", c.c_int64 * 4), ("faults", DWORD), ("total", DWORD),
        ("active", DWORD), ("terminated", DWORD),
    ]


def _bind(function, result, *args):
    function.restype = result
    function.argtypes = args
    return function


def _check(ok):
    if not ok:
        raise c.WinError(c.get_last_error())


class Job:
    def __init__(self):
        kernel = c.WinDLL("kernel32", use_last_error=True)
        create = _bind(kernel.CreateJobObjectW, HANDLE, c.c_void_p, c.c_wchar_p)
        configure = _bind(kernel.SetInformationJobObject, BOOL, HANDLE, DWORD, c.c_void_p, DWORD)
        self.assign = _bind(kernel.AssignProcessToJobObject, BOOL, HANDLE, HANDLE)
        self.query = _bind(kernel.QueryInformationJobObject, BOOL, HANDLE, DWORD,
                           c.c_void_p, DWORD, c.c_void_p)
        self.terminate = _bind(kernel.TerminateJobObject, BOOL, HANDLE, DWORD)
        self.release = _bind(kernel.CloseHandle, BOOL, HANDLE)
        # Popen closes the initial thread handle. Resume via the process handle.
        self.resume = _bind(c.WinDLL("ntdll").NtResumeProcess, c.c_long, HANDLE)
        self.handle = create(None, None)
        _check(self.handle)
        try:
            limits = Limits(flags=KILL_ON_JOB_CLOSE)
            _check(configure(self.handle, EXTENDED_LIMIT, c.byref(limits), c.sizeof(limits)))
        except BaseException:
            self.close()
            raise

    def attach(self, process):
        _check(self.assign(self.handle, int(process._handle)))
        if self.resume(int(process._handle)) < 0:
            raise OSError("failed to resume owned process")

    def finished(self):
        if self.handle:
            info = Accounting()
            _check(self.query(self.handle, BASIC_ACCOUNTING, c.byref(info), c.sizeof(info), None))
            if info.active:
                return False
            self.close()
        return True

    def stop(self):
        if self.handle:
            _check(self.terminate(self.handle, 1))

    def close(self):
        if self.handle:
            _check(self.release(self.handle))
            self.handle = None
