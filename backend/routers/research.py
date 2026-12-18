import json
import subprocess
import time

import psutil
from fastapi import APIRouter, HTTPException, Query

from balatro_lab import store as s
from balatro_lab.ollama import MODEL
from balatro_lab.worker import schedule

router = APIRouter()


@router.post("/jobs", status_code=202)
def start(spec: s.Spec):
    try:
        return {"id": s.submit(spec)}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/jobs/{job}/stop")
def stop(job: int):
    try:
        s.cancel(job)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"id": job}


@router.post("/autonomy")
def autonomy(spec: s.Spec | None = None):
    if spec and (spec.kind != "cycle" or spec.after or spec.model):
        raise HTTPException(422, "Schedule independent cycles only")
    schedule(spec)
    return {"enabled": bool(spec)}


@router.get("/events")
def history(
    job: int | None = None,
    kind: str | None = None,
    before: int | None = None,
    limit: int = Query(100, ge=1, le=500),
):
    return s.events(job, kind, limit, before)


@router.get("/models")
def models():
    return s.events(kind="model")


@router.post("/models/{model}/evaluate", status_code=202)
def benchmark(model: int, spec: s.Spec):
    rows = s.events(model, "model", 1)
    if not rows or rows[0]["payload"]["objective"] != spec.objective:
        raise HTTPException(422, "Incompatible model")
    return start(spec.model_copy(update={"kind": "benchmark", "model": model}))


@router.get("/jobs")
def jobs(before: int | None = None):
    with s.db() as c:
        rows = c.execute(
            """select *, (select json_object('stage',kind,'progress',json_extract(payload,'$.progress')) from events
        where job=jobs.id order by id desc limit 1) latest from jobs where (? is null or id<?) order by id desc limit 50""",
            (before, before),
        ).fetchall()
    return [
        dict(dict(r), spec=json.loads(r["spec"]), latest=json.loads(r["latest"]))
        for r in rows
    ]


@router.get("/monitor")
def monitor():
    with s.db() as c:
        control = c.execute("select * from control").fetchone()
    try:
        gpu, used, total = map(
            int,
            subprocess.check_output(
                [
                    "nvidia-smi",
                    "--query-gpu=utilization.gpu,memory.used,memory.total",
                    "--format=csv,noheader,nounits",
                ],
                text=True,
                timeout=2,
                stderr=subprocess.DEVNULL,
            )
            .splitlines()[0]
            .split(","),
        )
    except (OSError, ValueError, subprocess.SubprocessError, IndexError):
        gpu = used = total = None
    return {
        "worker": time.time() - control["heartbeat"] < 8,
        "autonomy": bool(control["schedule"]),
        "schedule": json.loads(control["schedule"]) if control["schedule"] else None,
        "agent": MODEL,
        "cpu": psutil.cpu_percent(interval=0.08),
        "ram": psutil.virtual_memory().percent,
        "gpu": gpu,
        "used": used,
        "total": total,
        "jobs": jobs(),
        "models": models(),
        "results": s.events(kind="results", limit=50),
        "findings": s.events(kind="finding", limit=20),
    }
