"""Run real checks under the supervisor profile without touching an existing ledger."""

import json
import os
import socket
import subprocess
import sys
from contextlib import ExitStack

from . import store, worker
from .containment import single
from .ollama import ROLES, local_client, model_digest, profiles


def probe(cuda=False):
    # A live unrelated PID must be out of reach even in a service starting as PID 1.
    with ExitStack() as stack:
        children = []
        for _ in range(2):
            child = stack.enter_context(
                subprocess.Popen(
                    [sys.executable, "-ISB", "-c", "import signal;signal.pause()"]
                )
            )
            stack.callback(child.kill)
            children.append(child)
        outside = children[-1].pid
        os.kill(outside, 0)
        report = single("probe", {"outside_pid": outside, "cuda": cuda}, gpu=cuda)
        os.kill(outside, 0)
    assert all(report["denials"].values()), report
    assert report["uid"] == report["gid"] == 65534
    assert report["seccomp"] == "2" and report["no_new_privileges"] == "1"
    assert int(report["capabilities"], 16) == 0
    for key, namespace in (("pid", "pid"), ("mount", "mnt"), ("net", "net")):
        assert report[key + "_ns"] != os.stat("/proc/self/ns/" + namespace).st_ino
    return report


def check(cycle=False):
    root = store.ROOT
    if (
        not store.HOME.name.startswith("probe-")
        or (store.HOME / "research.db").exists()
    ):
        raise RuntimeError("Only use a new diagnostics ledger")
    for path in [
        root / ".git",
        root.parents[1] / ".ssh",
        root.parents[1] / ".config",
        "/run/dbus/system_bus_socket",
        "/run/docker.sock",
        f"/run/user/{os.getuid()}/bus",
    ]:
        assert not os.path.exists(path), path
    status = {
        "pid": os.getpid(),
        "interfaces": socket.if_nameindex(),
        "env": sorted(os.environ),
    }
    assert status["pid"] == 1 and status["interfaces"] == [(1, "lo")], status
    try:
        socket.socket(socket.AF_INET)
    except OSError:
        status["ipv4"] = "denied"
    else:
        raise RuntimeError("Unexpected IPv4 access")
    assert not os.access(root / "src/balatro_lab/worker.py", os.W_OK)
    with local_client() as client:
        settings = profiles()
        digests = {
            model: model_digest(client, model)
            for model in sorted({settings[role] for role in ROLES})
        }
        status["ollama_digest"] = digests[settings["planner"]]
        status["roles"] = {
            role: {"model": settings[role], "digest": digests[settings[role]]}
            for role in ROLES
        }
        assert client.post("/api/pull", json={}).status_code == 404
    print("Coordinator", json.dumps(status), flush=True)
    info = probe(True)
    print("Compute", json.dumps(info), flush=True)
    store.init()
    for kind in ("train", "cycle") if cycle else ("train",):
        task = store.submit(
            store.Spec(
                kind=kind, device="cuda", games=2, workers=2, epochs=3, retries=0
            )
        )
        worker.main(once=True)
        with store.db() as c:
            state = c.execute("select status from jobs where id=?", (task,)).fetchone()[
                0
            ]
        if state != "done":
            raise RuntimeError(
                f"Check failed for {kind}. Inspect {store.HOME}/worker-{task}.log"
            )
        print(
            kind,
            state,
            store.events(task, "results", 1)[0]["payload"]["candidate"],
            flush=True,
        )
    (store.HOME / "report.json").write_text(
        json.dumps({"supervisor": status, "compute": info})
    )


if __name__ == "__main__":
    if "--study" in sys.argv:
        from .demo import demonstrate

        demonstrate()
    else:
        check("--cycle" in sys.argv)
