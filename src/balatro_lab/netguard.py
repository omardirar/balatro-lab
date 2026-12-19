"""Landlock egress restrictions for the three network-facing processes on x86-64."""

import ctypes as ct
import os
import platform

# Linux UAPI <linux/landlock.h>. ABI 10 covers TCP, UDP and pathname sockets.
CREATE, ADD, RESTRICT = 444, 445, 446
BIND_TCP, CONNECT_TCP = 1, 2
RESOLVE_UNIX = 1 << 16


def constrain(*, bind=None, connect=None, unix=None):
    """No new executables or external signals. Deny network access except specified ports."""
    if platform.machine() != "x86_64":
        raise RuntimeError("Unsupported Landlock syscall architecture")
    libc = ct.CDLL(None, use_errno=True)

    def checked(rc):
        if rc < 0:
            err = ct.get_errno()
            raise OSError(err, os.strerror(err))
        return rc

    if checked(libc.syscall(CREATE, 0, 0, 1)) < 10:
        raise RuntimeError("Linux Landlock ABI 10 or newer required")
    checked(libc.prctl(38, 1, 0, 0, 0))  # PR_SET_NO_NEW_PRIVS
    # handle execution, external pathname sockets, all TCP/UDP operations and
    # external abstract Unix sockets and signals. Only the rules below grant access.
    attr = (ct.c_uint64 * 3)(1 | RESOLVE_UNIX, 15, 3)
    ruleset = checked(libc.syscall(CREATE, ct.byref(attr), ct.sizeof(attr), 0))
    try:
        for perm, port in ((BIND_TCP, bind), (CONNECT_TCP, connect)):
            if port is not None:
                if type(port) is not int or not (
                    1024 <= port < 65536 or (perm == CONNECT_TCP and port == 443)
                ):
                    raise ValueError("Invalid port")
                rule = (ct.c_uint64 * 2)(perm, port)
                checked(libc.syscall(ADD, ruleset, 2, ct.byref(rule), 0))
        if unix:
            fd = os.open(unix, os.O_PATH | os.O_CLOEXEC | os.O_NOFOLLOW)
            try:
                path = (ct.c_uint64 * 2)(RESOLVE_UNIX, fd)
                checked(libc.syscall(ADD, ruleset, 1, ct.byref(path), 0))
            finally:
                os.close(fd)
        checked(libc.syscall(RESTRICT, ruleset, 8))
    finally:
        os.close(ruleset)
