"""Render and install the native systemd user services on the local workstation."""

import argparse
import fcntl
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
TEMPLATES = ROOT / "deploy/user"
CONFIG = Path.home() / ".config"
UNITS = CONFIG / "systemd/user"
RUNTIME = Path(f"/run/user/{os.getuid()}/systemd/user")
LABEL = "# Managed by Balatro Lab scripts/services.py\n"
NAMES = {
    "worker": [
        "reader.socket",
        "reader.service",
        "inference.socket",
        "inference.service",
        "worker.service",
    ],
    "local": ["inference.socket", "inference.service", "serve.socket", "serve.service"],
    "lan": ["lan.service"],
}


def checked(*args):
    return subprocess.run(
        args, check=True, text=True, capture_output=True
    ).stdout.strip()


def systemctl(*args):
    subprocess.run(["systemctl", "--user", *args], check=True)


def filename(name):
    return "balatro-lab-" + name


def render(name):
    for path in (ROOT, Path(sys.base_prefix)):
        if not re.fullmatch(r"/[A-Za-z0-9_./-]+", str(path)):
            raise ValueError(
                "Service paths must be absolute and contain plain characters"
            )
    if sys.version_info[:2] != (3, 12) or Path(sys.prefix) != ROOT / ".venv":
        raise ValueError("Run .venv/bin/python scripts/services.py")
    rev = checked("git", "-C", str(ROOT), "rev-parse", "HEAD")
    template = (TEMPLATES / filename(name)).read_text()
    return LABEL + template.replace(
        "@BASE@", (TEMPLATES / "base.conf").read_text()
    ).replace("@WEB@", (TEMPLATES / "web.conf").read_text()).replace(
        "@ROOT@", str(ROOT)
    ).replace("@PYTHON@", str(Path(sys.base_prefix).parent)).replace("@REV@", rev)


def write(path, text):
    path.parent.mkdir(exist_ok=True, parents=True)
    if path.is_symlink() or (path.exists() and not path.read_text().startswith(LABEL)):
        raise RuntimeError(f"Refusing to overwrite an unmanaged unit at {path}")
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as f:
        f.write(text)
        temp = f.name
    os.replace(temp, path)


def verify():
    with tempfile.TemporaryDirectory() as folder:
        paths = []
        for name in sorted({n for ns in NAMES.values() for n in ns}):
            path = Path(folder) / filename(name)
            write(path, render(name))
            paths.append(path)
        subprocess.run(["systemd-analyze", "--user", "verify", *paths], check=True)


def install(components):
    DATA.mkdir(exist_ok=True)
    with (DATA / "admission.lock").open("a") as permit:
        try:
            fcntl.flock(permit, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError(
                "Planning or an experiment is running. Pause and drain first."
            ) from exc
        _install(components)


def _install(components):
    modules = list(dict.fromkeys(n for k in components for n in NAMES[k]))
    if "lan" in components:
        config = CONFIG / "balatro-lab/lan.toml"
        config.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
        from balatro_lab.gateway import Network, profile

        if not config.exists():
            template = (ROOT / "deploy/lan.toml").read_text()
            uuid = profile(tomllib.loads(template)["interface"])
            if not uuid:
                raise RuntimeError(
                    "Connect to home Wi-Fi before enrolling the LAN gateway"
                )
            parsed = Network.model_validate(
                tomllib.loads(template.replace("@HOME_WIFI_UUID@", uuid))
            )
            if not parsed.address():
                raise RuntimeError(
                    "Active network does not match the configured subnet"
                )
            with config.open("x") as f:
                f.write(template.replace("@HOME_WIFI_UUID@", uuid))
        Network.model_validate(tomllib.loads(config.read_text()))
        if not (ROOT / "src/balatro_lab/gateway.py").exists():
            raise RuntimeError("Missing gateway")
    if {"worker", "local"}.intersection(components) and (DATA / "research.db").exists():
        with sqlite3.connect(f"file:{DATA}/research.db?mode=ro", uri=True) as con:
            if con.execute("select 1 from jobs where status='running'").fetchone():
                raise RuntimeError("An experiment is running. Deploy after completion.")
    changed = []
    for name in modules:
        path = UNITS / filename(name)
        unit = render(name)
        if not path.exists() or path.read_text() != unit:
            write(path, unit)
            changed.append(name)
    for name in ("worker.service", "serve.service"):
        if name in modules:
            transient = checked(
                "systemctl",
                "--user",
                "show",
                "-p",
                "Transient",
                "--value",
                filename(name),
            )
            if transient == "yes":
                systemctl("stop", filename(name))
    systemctl("daemon-reload")
    if "reader.socket" in modules:
        systemctl("start", filename("reader.socket"))
        systemctl("try-restart", filename("reader.service"))
    if "inference.socket" in modules:
        systemctl("start", filename("inference.socket"))
        systemctl("try-restart", filename("inference.service"))
    for component in components:
        target = filename(NAMES[component][-1])
        systemctl("enable", target)
        systemctl("restart", target)
        systemctl("is-active", target)


def probe(cycle, study=False, *, soak_hours=0, profile=False):
    from balatro_lab.evaluate import qualification

    for name in (
        "reader.socket",
        "reader.service",
        "inference.socket",
        "inference.service",
    ):
        write(UNITS / filename(name), render(name))
    systemctl("daemon-reload")
    systemctl("start", filename("inference.socket"))
    # Namespace, mounts and cgroup settings match the worker, but use a separate ledger.
    work = ROOT / "data" / f"probe-{time.time_ns()}"
    work.mkdir(mode=0o700)
    if (DATA / "models.json").is_file():
        shutil.copyfile(DATA / "models.json", work / "models.json")
    report = qualification()
    shutil.copyfile(ROOT / "data" / report, work / report)
    name = filename("probe.service")
    template = render("worker.service").split("[Install]")[0]
    if soak_hours or profile:
        command = "balatro_lab.acceptance " + (
            "--profile" if profile else f"--soak-hours {soak_hours}"
        )
    else:
        command = "balatro_lab.diagnostics" + (
            " --study" if study else " --cycle" if cycle else ""
        )
    text = (
        template.replace("Restart=on-failure", "Restart=no")
        .replace("Type=exec", "Type=oneshot")
        .replace("balatro_lab.worker", command)
        .replace(f"LAB_HOME={DATA} ", f"LAB_HOME={work} ")
        .replace(f"BindPaths={DATA} ", f"BindPaths={work} ")
        .replace(f"ReadWritePaths={DATA}\n", f"ReadWritePaths={work}\n")
        + f"\nTimeoutStartSec={max(1800, (soak_hours + 18) * 3600 if soak_hours else 0)}\n"
    )
    write(RUNTIME / name, text)
    systemctl("daemon-reload")
    print("Test output:", work, flush=True)
    try:
        systemctl("start", name)
    finally:
        subprocess.run(
            ["journalctl", "--user-unit", name, "--no-pager", "-n", "18", "-o", "cat"],
            check=False,
        )
        (RUNTIME / name).unlink()
        systemctl("daemon-reload")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["verify", "install", "probe"])
    parser.add_argument("--component", choices=list(NAMES), action="append")
    options = parser.add_mutually_exclusive_group()
    options.add_argument(
        "--soak-hours", type=int, choices=range(1, 169), metavar="HOURS"
    )
    options.add_argument("--profile", action="store_true")
    options.add_argument(
        "--cycle",
        action="store_true",
        help="Include a real local Qwen cycle in the separate probe ledger",
    )
    options.add_argument(
        "--study",
        action="store_true",
        help="Run a live technical prototype and recall probe",
    )
    args = parser.parse_args()
    verify()
    if args.action == "install":
        install(args.component or ["worker", "local"])
    if args.action == "probe":
        probe(
            args.cycle,
            args.study,
            soak_hours=args.soak_hours or 0,
            profile=args.profile,
        )
