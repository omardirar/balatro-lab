"""Operational samples. Research records live in a separate, append-only ledger."""

import json
import os
import sqlite3
import subprocess
import tempfile
import time

import psutil

from . import store


def gpu_status():
    try:
        values = subprocess.check_output(
            [
                "/usr/bin/nvidia-smi",
                "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=2,
            stderr=subprocess.DEVNULL,
            env={"PATH": "/usr/bin"},
        ).splitlines()[0]
        gpu, used, total, temperature = (
            float(v) if v.strip().replace(".", "", 1).isdigit() else None
            for v in values.split(",")
        )
        return {"gpu": gpu, "used": used, "total": total, "temperature": temperature}
    except (OSError, ValueError, subprocess.SubprocessError, IndexError):
        return {"gpu": None, "used": None, "total": None, "temperature": None}


def check_sqlite(path):
    if not path.is_file():
        return None
    try:
        with sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=3) as conn:
            return (
                conn.execute("pragma integrity_check(1)").fetchone()[0] == "ok"
                and not conn.execute("pragma foreign_key_check").fetchone()
            )
    except sqlite3.Error:
        return False


def latest():
    try:
        data = json.loads((store.HOME / "worker-health.json").read_text())
        if time.time() - data["sampled_at"] < 20:
            return data
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {}


class Monitor:
    """Sample inside the supervised coordinator. Web processes need no GPU devices."""

    def __init__(self):
        from .diagnostics import probe

        self.info = {}
        self.last = 0.0
        self.process = psutil.Process()
        self.children = {}
        self.process.cpu_percent()
        psutil.cpu_percent()
        probe(False)
        self.info["compute_checked"] = time.time()
        try:
            self.info["cuda"] = probe(True)["cuda"]
        except (RuntimeError, OSError, ValueError):
            self.info["cuda"] = None
        self.update()

    def update(self):
        if time.monotonic() - self.last < 5:
            return
        self.last = time.monotonic()
        if time.time() - self.info.get("integrity_checked", 0) > 3600:
            self.info["integrity"] = {
                name: check_sqlite(store.HOME / f"{name}.db")
                for name in ("research", "catalog", "notebook")
            }
            self.info["integrity_checked"] = time.time()
        disk = psutil.disk_usage(store.HOME)
        memory = psutil.virtual_memory()
        children = {}
        rss = self.process.memory_info().rss
        cpu = self.process.cpu_percent()
        for proc in self.process.children(recursive=True):
            try:
                proc = self.children.get(proc, proc)
                rss += proc.memory_info().rss
                cpu += proc.cpu_percent()
                children[proc] = proc
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        self.children = children
        self.info.update(
            gpu_status(),
            sampled_at=time.time(),
            cpu=psutil.cpu_percent(),
            ram=memory.percent,
            ram_total=memory.total,
            disk_free=disk.free,
            disk_total=disk.total,
            process_cpu=cpu,
            process_rss=rss,
        )
        with tempfile.NamedTemporaryFile(dir=store.HOME, mode="w", delete=False) as f:
            json.dump(self.info, f)
        os.replace(f.name, store.HOME / "worker-health.json")
