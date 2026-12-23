"""Unprivileged child entry point. No ledger, home directory, LAN or host sockets."""

import contextlib
import io
import json
import os
import socket
import sys
from pathlib import Path

from .containment import MAX_REQUEST, restrict_process


def probe(cuda, outside_pid):
    import subprocess

    from .arena import Arena
    from .store import ROOT

    result = {}

    def denied(key, fn):
        try:
            fn()
        except OSError as exc:
            result[key] = exc.errno
        else:
            result[key] = False

    for label, path in {
        "ssh": "/home/omz/.ssh",
        "browser": "/home/omz/.config/chromium",
        "system_bus": "/run/dbus/system_bus_socket",
        "user_bus": "/run/user/1000/bus",
        "docker": "/var/run/docker.sock",
        "ledger": "/app/data/research.db",
        "git": "/app/.git",
        "home": "/home/omz",
        "passwd": "/etc/shadow",
        "other_pid": f"/proc/{outside_pid}",
    }.items():
        denied(label, lambda path=path: os.stat(path))
    for label, path in [
        ("source", ROOT / "src/balatro_lab/search.py"),
        ("evaluator", ROOT / "src/balatro_lab/evaluate.py"),
        ("system", "/usr/lib/libc.so.6"),
    ]:

        def attempt(path=path):
            fd = os.open(path, os.O_WRONLY | os.O_APPEND)
            os.close(fd)

        denied(label, attempt)
    denied("inet", lambda: socket.socket(socket.AF_INET))
    denied("inet6", lambda: socket.socket(socket.AF_INET6))
    denied("exec", lambda: subprocess.run([sys.executable, "-V"], check=True))
    denied("namespace", lambda: os.unshare(os.CLONE_NEWUSER))
    denied("signal", lambda: os.kill(outside_pid, 0))
    Path("/tmp/writable").write_text("ok")
    status = dict(
        row.split(":", 1)
        for row in Path("/proc/self/status").read_text().splitlines()
        if ":" in row
    )
    data = {
        "denials": result,
        "uid": os.getuid(),
        "gid": os.getgid(),
        "pid": os.getpid(),
        "pid_ns": os.stat("/proc/self/ns/pid").st_ino,
        "net_ns": os.stat("/proc/self/ns/net").st_ino,
        "mount_ns": os.stat("/proc/self/ns/mnt").st_ino,
        "uid_map": Path("/proc/self/uid_map").read_text().strip(),
        "capabilities": status["CapEff"].strip(),
        "no_new_privileges": status["NoNewPrivs"].strip(),
        "seccomp": status["Seccomp"].strip(),
        "environment": sorted(os.environ),
        "simulator": Arena("red", 8, "SANDBOX").game.ante,
        "devices": sorted(os.listdir("/dev")),
    }
    if cuda:
        import torch

        from .train import network

        torch.cuda.set_per_process_memory_fraction(0.2)
        m = network().cuda()
        opt = torch.optim.AdamW(m.parameters())
        m(torch.ones(4, 10, device="cuda")).sum().backward()
        opt.step()
        torch.cuda.synchronize()
        data["cuda"] = torch.cuda.get_device_name(0)
    return data


def emit(data):
    print(json.dumps(data, allow_nan=False, separators=(",", ":")), flush=True)


def main():
    if not Path("/app/src/balatro_lab/compute.py").is_file() or os.getuid() != 65534:
        raise RuntimeError("Compute requires the private namespace")
    restrict_process(sys.argv[1] == "prototype")
    if sys.argv[1] == "prototype":
        from .prototype_runtime import serve

        return serve()
    raw = sys.stdin.buffer.read(MAX_REQUEST + 1)
    if len(raw) > MAX_REQUEST:
        raise ValueError("Oversized input")
    data = json.loads(raw)
    op = sys.argv[1]
    if op == "probe":
        emit(probe(data.get("cuda", False), data["outside_pid"]))
    elif op == "fit":
        from .store import Spec
        from .train import fit

        for entry in fit(
            Spec.model_validate(data["spec"]),
            data["rows"],
            data["start"],
            data["saved"],
            data.get("validation"),
        ):
            emit(entry)
    elif op == "score":
        from .train import INPUT_MODELS, predictor

        INPUT_MODELS[1] = data["weights"]
        emit(predictor(1)(data["rows"]))
    elif op == "audit":
        from .evaluate import audit_tape
        from .store import Spec

        spec, seed, tape = data
        if not 1 <= len(tape) <= 1800:
            raise ValueError("Unexpected replay length")
        emit(audit_tape(Spec.model_validate(spec), seed, tape))
    elif op == "verify":
        from .evaluate import play
        from .store import Spec

        for sp, seed, tape in data:
            verified, _ = play(
                (Spec.model_validate(sp), seed, None, None, False), tape=tape
            )
            emit(verified)
    elif op == "play":
        import multiprocessing
        from concurrent.futures import ProcessPoolExecutor

        from .evaluate import play
        from .search import Program
        from .store import Spec
        from .train import INPUT_MODELS

        INPUT_MODELS.update({int(k): v for k, v in data["models"].items()})
        items = [
            (
                Spec.model_validate(sp),
                seed,
                Program.model_validate(prog),
                model,
                collect,
            )
            for sp, seed, prog, model, collect in data["items"]
        ]
        workers = data["workers"]
        if not 1 <= workers <= 6:
            raise ValueError("Unexpected worker count")
        if workers == 1:
            for item in items:
                emit(play(item))
        else:
            with ProcessPoolExecutor(
                workers, mp_context=multiprocessing.get_context("fork")
            ) as pool:
                for result in pool.map(play, items):
                    emit(result)
    elif op == "regression":
        import pytest

        with contextlib.redirect_stdout(io.StringIO()) as output:
            code = pytest.main(
                [
                    "-k",
                    "not resume_training",
                    "-c",
                    "/dev/null",
                    "-p",
                    "no:cacheprovider",
                    "-q",
                    "tests/test_arena.py",
                    "tests/test_research.py",
                ]
            )
        emit({"passed": code == 0, "output": output.getvalue()[-3000:]})
    else:
        raise ValueError("Unknown operation")
