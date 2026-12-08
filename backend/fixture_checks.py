"""Trusted checks for the discovery fixture's canonical source and cases."""

import ctypes
import errno
import json
import sys


def failed_cases(source: str, cases: list[tuple[str, int, int | bool]]) -> list[str]:
    namespace = {}
    # The discovery runner supplies canonical source, never provider text.
    exec(source, namespace)
    return [name for name, argument, expected in cases if namespace[name](argument) != expected]


def disable_network() -> None:
    """Install a Linux seccomp filter before running any fixture checks."""
    seccomp = ctypes.CDLL("libseccomp.so.2")
    seccomp.seccomp_init.argtypes = [ctypes.c_uint32]
    seccomp.seccomp_init.restype = ctypes.c_void_p
    seccomp.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    seccomp.seccomp_rule_add.argtypes = [
        ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint,
    ]
    seccomp.seccomp_load.argtypes = [ctypes.c_void_p]
    seccomp.seccomp_release.argtypes = [ctypes.c_void_p]
    allow = 0x7FFF0000  # SCMP_ACT_ALLOW
    deny = 0x00050000 | errno.EPERM  # SCMP_ACT_ERRNO(EPERM)
    context = seccomp.seccomp_init(allow)
    if not context:
        raise RuntimeError("could not initialize test network filter")
    try:
        # The child starts with only pipe descriptors. Deny acquiring sockets
        # directly and through the alternative io_uring submission interface.
        for name in (b"socket", b"socketpair", b"io_uring_setup"):
            syscall = seccomp.seccomp_syscall_resolve_name(name)
            if syscall == -1 or seccomp.seccomp_rule_add(context, deny, syscall, 0):
                raise RuntimeError("could not configure test network filter")
        if seccomp.seccomp_load(context):
            raise RuntimeError("could not install test network filter")
    finally:
        seccomp.seccomp_release(context)


if __name__ == "__main__":
    try:
        disable_network()
    except (OSError, RuntimeError):
        sys.exit(2)

    source, cases, require_coverage = json.load(sys.stdin)
    failures = failed_cases(source, cases)
    if require_coverage and len({arg for name, arg, _ in cases if name == "double"}) < 2:
        failures.append("missing_double_coverage")
    print(json.dumps(failures))
    sys.exit(bool(failures))
