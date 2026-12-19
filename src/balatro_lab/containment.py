"""Linux-only compute boundary. No fallback to a less restricted child."""

import ctypes as ct
import json
import os
import signal
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

GPU_NODES = ["nvidia0", "nvidiactl", "nvidia-uvm"]
MAX_REQUEST = 64 << 20
MAX_RECORD = 4 << 20


def sandbox_command(op: str, gpu: bool) -> list[str]:
    if op not in {
        "play",
        "fit",
        "verify",
        "audit",
        "regression",
        "prototype",
        "probe",
        "score",
    }:
        raise ValueError("Unknown compute operation")
    args = [
        "/usr/bin/bwrap",
        "--unshare-all",
        "--unshare-user",
        "--disable-userns",
        "--uid",
        "65534",
        "--gid",
        "65534",
        "--cap-drop",
        "ALL",
        "--new-session",
        "--die-with-parent",
        "--clearenv",
        "--ro-bind",
        "/usr/lib",
        "/usr/lib",
        "--symlink",
        "usr/lib",
        "/lib",
        "--symlink",
        "usr/lib",
        "/lib64",
        "--symlink",
        "lib",
        "/usr/lib64",
        "--ro-bind",
        sys.base_prefix,
        "/python",
        "--ro-bind",
        "/etc/ld.so.cache",
        "/etc/ld.so.cache",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--size",
        str(16 << 20 if op == "prototype" else 1024**3),
        "--tmpfs",
        "/tmp",
        "--chdir",
        "/app",
    ]
    if op == "prototype":
        if gpu:
            raise ValueError("CPU-only prototype")
        for file in (
            "__init__.py",
            "compute.py",
            "containment.py",
            "prototype_runtime.py",
        ):
            args.extend(
                [
                    "--ro-bind",
                    str(ROOT / "src/balatro_lab" / file),
                    "/app/src/balatro_lab/" + file,
                ]
            )
    else:
        args.extend(
            [
                "--ro-bind",
                sysconfig.get_path("purelib"),
                "/pkgs",
                "--ro-bind",
                str(ROOT / "src"),
                "/app/src",
            ]
        )
    if gpu:
        for node in GPU_NODES:
            path = f"/dev/{node}"
            args.extend(["--dev-bind", path, path])
    if op == "regression":
        for path in ("tests", "pyproject.toml"):
            args.extend(["--ro-bind", str(ROOT / path), "/app/" + path])
    for key, value in {
        "PATH": "/python/bin",
        "HOME": "/tmp",
        "LAB_HOME": "/tmp/research",
        "LANG": "C.UTF-8",
        "OMP_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
    }.items():
        args.extend(["--setenv", key, value])
    # Explicit import paths avoid the host's editable-install .pth and startup hooks.
    return args + [
        "--remount-ro",
        "/",
        "--",
        "/python/bin/python3.12",
        "-IBS",
        "-c",
        'import sys;sys.path[:0]=["/app/src","/app","/pkgs"];from balatro_lab.compute import main;main()',
        op,
    ]


def restrict_process(prototype=False):
    """Deny new executables, namespaces and non-Unix sockets after namespace setup."""
    import errno
    import resource
    import socket

    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (128 << 20, 128 << 20))
    resource.setrlimit(resource.RLIMIT_NOFILE, (512, 512))
    sec = ct.CDLL("libseccomp.so.2")
    sec.seccomp_init.restype = ct.c_void_p
    ctx = ct.c_void_p(sec.seccomp_init(0x7FFF0000))  # SCMP_ACT_ALLOW
    if not ctx:
        raise RuntimeError("seccomp unavailable")

    class Compare(ct.Structure):
        _fields_ = [
            ("arg", ct.c_uint),
            ("op", ct.c_uint),
            ("a", ct.c_uint64),
            ("b", ct.c_uint64),
        ]

    def forbid(name, cond=None, code=errno.EPERM):
        nr = sec.seccomp_syscall_resolve_name(name.encode())
        if nr < 0:
            raise RuntimeError(f"Unknown syscall {name}")
        rc = sec.seccomp_rule_add_array(
            ctx,
            0x50000 | code,
            nr,
            int(cond is not None),
            ct.byref(cond) if cond is not None else None,
        )
        if rc:
            raise RuntimeError(f"Failed to deny {name} ({rc})")

    try:
        for name in [
            "execve",
            "execveat",
            "ptrace",
            "process_vm_readv",
            "process_vm_writev",
            "pidfd_getfd",
            "unshare",
            "setns",
            "mount",
            "mount_setattr",
            "move_mount",
            "umount2",
            "fsopen",
            "fsconfig",
            "fsmount",
            "fspick",
            "open_tree",
            "pivot_root",
            "chroot",
            "bpf",
            "perf_event_open",
            "userfaultfd",
            "io_uring_setup",
            "io_uring_enter",
            "io_uring_register",
            "keyctl",
            "request_key",
            "add_key",
            "kexec_load",
            "init_module",
            "finit_module",
            "delete_module",
            "open_by_handle_at",
            "reboot",
            "swapon",
            "swapoff",
            "setuid",
            "setgid",
            "setresuid",
            "setresgid",
            "setgroups",
            "chmod",
            "fchmod",
            "fchmodat",
        ]:
            forbid(name)
        # Force libc to fall back to clone. Permit ordinary threads and process pools.
        forbid("clone3", code=errno.ENOSYS)
        for bit in (
            0x80,
            0x20000,
            0x2000000,
            0x4000000,
            0x8000000,
            0x10000000,
            0x20000000,
            0x40000000,
        ):
            forbid("clone", Compare(0, 7, bit, bit))  # SCMP_CMP_MASKED_EQ
        for call in ("socket", "socketpair"):
            forbid(call, Compare(0, 1, socket.AF_UNIX, 0))  # SCMP_CMP_NE
        if prototype:
            for call in (
                "fork",
                "vfork",
                "clone",
                "socket",
                "socketpair",
                "memfd_create",
                "setsid",
            ):
                forbid(call)
            for cap, limit in [
                (resource.RLIMIT_CPU, 30),
                (resource.RLIMIT_AS, 1024 << 20),
                (resource.RLIMIT_FSIZE, 1 << 20),
            ]:
                resource.setrlimit(cap, (limit, limit))
        if sec.seccomp_load(ctx):
            raise RuntimeError("Failed to load seccomp")
    finally:
        sec.seccomp_release(ctx)


def invoke(op, request, gpu=False):
    """Bound both directions. Only JSON travels back, never pickled Python objects."""
    if op == "probe":
        request = {**request, "outside_pid": request.get("outside_pid", os.getpid())}
    body = json.dumps(request, allow_nan=False, separators=(",", ":")).encode()
    if len(body) > MAX_REQUEST:
        raise ValueError("Compute input exceeds budget")
    with tempfile.TemporaryFile() as source, tempfile.TemporaryFile() as errors:
        source.write(body)
        source.seek(0)
        proc = subprocess.Popen(
            sandbox_command(op, gpu),
            env={"PATH": "/usr/bin"},
            stdin=source,
            stdout=subprocess.PIPE,
            stderr=errors,
            close_fds=True,
        )
        try:
            total = 0
            while line := proc.stdout.readline(MAX_RECORD + 1):
                total += len(line)
                if len(line) > MAX_RECORD or total > 128 << 20:
                    raise ValueError("Compute output exceeds budget")
                from .protocol import strict_loads

                yield strict_loads(line)
            if proc.wait() != 0:
                errors.seek(max(0, errors.tell() - 2500))
                raise RuntimeError(
                    f"Isolated {op} failed: " + errors.read().decode(errors="replace")
                )
        finally:
            if proc.poll() is None:
                proc.send_signal(signal.SIGKILL)
                proc.wait()
            proc.stdout.close()


def single(op, request, gpu=False):
    (result,) = invoke(op, request, gpu)
    return result
