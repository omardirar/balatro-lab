"""Only these routes are mounted on the dashboard Unix socket."""

import shutil
import time
from functools import lru_cache

import httpx
import psutil
from fastapi import APIRouter

from balatro_lab import health, ollama, store

router = APIRouter()


@lru_cache(maxsize=1)
def inference_status(interval):
    info = {"available": False, "model": ollama.MODEL, "loaded": None}
    try:
        with ollama.local_client(timeout=2) as client:
            info["digest"] = ollama.model_digest(client)
            info["available"] = True
            active = ollama.response(client, "/api/ps").get("models", [])
            match = next((r for r in active if r.get("name") == ollama.MODEL), None)
            info["loaded"] = match is not None
            if match:
                info.update(
                    {k: match.get(k) for k in ("size", "size_vram", "context_length")}
                )
    except (ValueError, TypeError, KeyError, AttributeError, httpx.HTTPError):
        pass
    return info


@router.get("/health")
def status():
    with store.read() as c:
        heartbeat = c.execute("select heartbeat from control where id=1").fetchone()[0]
    disk = shutil.disk_usage(store.HOME)
    return {
        "service": "balatro-lab",
        "api": 1,
        "time": time.time(),
        "worker": time.time() - heartbeat < 12,
        "heartbeat": heartbeat or None,
        "ollama": inference_status(int(time.monotonic() / 12)),
        "cpu": psutil.cpu_percent(interval=0.07),
        "ram": psutil.virtual_memory().percent,
        "disk_free": disk.free,
        "disk_total": disk.total,
        **health.latest(),
    }
