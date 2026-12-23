"""The narrow operator API available through the private dashboard socket."""

import json
import time
from functools import lru_cache
from typing import Literal

import httpx
from fastapi import APIRouter, Header, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from balatro_lab import (
    conversation,
    health,
    live,
    notebook,
    ollama,
    portfolio,
    records,
    store,
)

router = APIRouter()


class StrictBody(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Autonomy(StrictBody):
    enabled: bool
    spec: store.Spec | None = None

    @model_validator(mode="after")
    def valid_schedule(self):
        if self.enabled and (
            self.spec is None
            or self.spec.kind != "cycle"
            or self.spec.after is not None
            or self.spec.model is not None
        ):
            raise ValueError("Autonomy requires an independent cycle")
        return self


class ResearchControl(StrictBody):
    action: Literal["start", "pause", "resume", "stop"]


class Priority(StrictBody):
    priority: int = Field(ge=0, le=5)


class Question(StrictBody):
    question: str = Field(min_length=1, max_length=2000)


class DigestSettings(StrictBody):
    enabled: bool
    hours: int = Field(ge=1, le=168)


class Evaluation(StrictBody):
    spec: store.Spec

    @model_validator(mode="after")
    def benchmark_only(self):
        if self.spec.kind != "benchmark" or self.spec.model is None:
            raise ValueError("A model benchmark is required")
        return self


@router.get("/programme")
def programme(
    q: str = Query("", max_length=160),
    limit: int = Query(8, ge=1, le=30),
    before: int | None = Query(None, ge=1),
):
    from balatro_lab import library

    return (
        library.programme(limit, before)
        | {"portfolio": portfolio.snapshot()}
        | {"matches": library.search(q, 10) if q else []}
    )


@router.get("/health")
def status():
    with store.read() as c:
        heartbeat = c.execute("select heartbeat from control where id=1").fetchone()[0]
    sample = health.latest()
    return {
        "service": "balatro-lab",
        "api": 1,
        "time": time.time(),
        "worker": time.time() - heartbeat < 12,
        "heartbeat": heartbeat or None,
        "ollama": inference_status(int(time.monotonic() / 12)),
        "stale": not sample,
        **dict.fromkeys(
            (
                "cpu",
                "ram",
                "disk_free",
                "disk_total",
                "gpu",
                "used",
                "total",
                "process_cpu",
                "process_rss",
            )
        ),
        **sample,
    }


@lru_cache(maxsize=1)
def inference_status(interval):
    info = {"available": False, "model": ollama.MODEL, "loaded": None}
    try:
        profiles = ollama.profiles()
        info.update(model=profiles["planner"], profiles=profiles)
        with ollama.local_client(timeout=2) as client:
            info["digest"] = ollama.model_digest(client, info["model"])
            info["available"] = True
            active = ollama.response(client, "/api/ps").get("models", [])
            info["resident"] = [
                r["name"] for r in active if r.get("name") in ollama.MODELS
            ]
            match = next((r for r in active if r.get("name") == info["model"]), None)
            info["loaded"] = match is not None
            if match:
                info.update(
                    {k: match.get(k) for k in ("size", "size_vram", "context_length")}
                )
    except (ValueError, TypeError, KeyError, AttributeError, httpx.HTTPError):
        pass
    return info


@router.get("/snapshot")
def snapshot():
    return live.frame()


@router.get("/stream")
async def feed(
    after: int | None = Query(None, ge=0, le=2**63 - 1),
    last_event_id: int | None = Header(None, ge=0, le=2**63 - 1),
):
    cursor = last_event_id if last_event_id is not None else after
    return StreamingResponse(
        live.stream(cursor),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no"},
    )


@router.get("/overview")
def overview():
    return records.overview()


@router.get("/activity")
def activity(
    before: int | None = Query(None, ge=1),
    limit: int = Query(30, ge=1, le=100),
    kind: str | None = Query(None, max_length=32),
):
    return records.event_page(before=before, limit=limit, kind=kind)


@router.get("/notes")
def notes(
    before: int | None = Query(None, ge=1),
    limit: int = Query(20, ge=1, le=100),
    job: int | None = Query(None, ge=1),
    deck: str | None = None,
    stake: int | None = Query(None, ge=1, le=8),
):
    return notebook.entries(
        "note", before=before, limit=limit, job=job, deck=deck, stake=stake
    )


@router.get("/memory")
def memory(
    thread: int | None = Query(None, ge=1, le=10**15),
    before: int | None = Query(None, ge=1),
    limit: int = Query(30, ge=1, le=100),
    category: notebook.Category | None = None,
    label: str | None = Query(None, max_length=32),
    q: str = Query("", max_length=120),
    deck: str | None = None,
    stake: int | None = Query(None, ge=1, le=8),
):
    return notebook.entries(
        "memory",
        before=before,
        limit=limit,
        category=category,
        thread=thread,
        label=label,
        q=q,
        deck=deck,
        stake=stake,
    )


@router.post("/memory", status_code=201)
def add_memory(body: notebook.Annotation):
    try:
        return {"id": notebook.annotation(body)}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/experiments")
def experiments(
    before: int | None = Query(None, ge=1),
    limit: int = Query(20, ge=1, le=100),
    query: str = Query("", max_length=120),
    deck: str | None = None,
    stake: int | None = Query(None, ge=1, le=8),
    objective: Literal["gold", "endless"] | None = None,
    status: Literal["queued", "running", "done", "failed", "cancelled", "blocked"]
    | None = None,
    kind: Literal["cycle", "benchmark", "train", "prototype", "final"] | None = None,
    active: bool = False,
    compact: bool = False,
):
    return records.page(
        before=before,
        limit=limit,
        query=query,
        deck=deck,
        stake=stake,
        objective=objective,
        status=status,
        kind=kind,
        active=active,
        compact=compact,
    )


@router.get("/experiments/{job}")
def experiment(job: int):
    item = records.detail(job)
    if item is None:
        raise HTTPException(404, "Unknown experiment")
    return item


@router.get("/experiments/{job}/events")
def experiment_events(
    job: int,
    before: int | None = Query(None, ge=1),
    limit: int = Query(50, ge=1, le=200),
    kind: str | None = Query(None, max_length=32),
):
    if records.detail(job) is None:
        raise HTTPException(404, "Unknown experiment")
    return records.event_page(job=job, before=before, limit=limit, kind=kind)


@router.get("/experiments/{job}/samples")
def experiment_samples(job: int):
    item = records.detail(job)
    if item is None:
        raise HTTPException(404, "Unknown experiment")
    return {"items": item.get("games", [])}


@router.get("/models")
def models(limit: int = Query(50, ge=1, le=100)):
    with store.read() as c:
        rows = c.execute(
            """select j.id,e.payload,e.created from events e join jobs j on j.id=e.job
            where e.kind='model' and """
            + records.DEVELOPMENT
            + " order by e.id desc limit ?",
            (limit,),
        ).fetchall()
    result = []
    for row in rows:
        data = json.loads(row["payload"])
        result.append(
            {
                "job": row["id"],
                "created": row["created"],
                **{
                    key: data.get(key)
                    for key in (
                        "objective",
                        "device",
                        "epoch",
                        "sha256",
                        "teacher",
                    )
                },
            }
        )
    return {"items": result}


@router.get("/matrix")
def matrix(
    cohort: Literal["development", "adaptive", "heldout", "qualification"] = "adaptive",
    objective: Literal["gold", "endless"] = "gold",
):
    return records.matrix(cohort, objective)


@router.get("/digests")
def digests(limit: int = Query(20, ge=1, le=100)):
    return notebook.entries("digest", limit=limit)


@router.post("/digests/settings")
def digest_settings(body: DigestSettings):
    return {"id": notebook.save("settings", body.model_dump())}


@router.get("/conversation")
def conversation_history(limit: int = Query(20, ge=1, le=50)):
    return notebook.entries("chat", limit=limit)


@router.post("/conversation", status_code=201)
def ask(body: Question):
    try:
        return conversation.answer(body.question.strip())
    except (ValueError, TypeError, KeyError, httpx.HTTPError) as exc:
        raise HTTPException(503, "Local research assistant is unavailable") from exc


@router.post("/control/jobs", status_code=202)
def start_job(spec: store.Spec):
    if spec.kind == "prototype":
        raise HTTPException(422, "Prototypes require a scientist direction")
    if spec.kind == "final":
        raise HTTPException(422, "Final evaluation is local operator only")
    try:
        return {"id": store.submit(spec)}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/control/benchmark", status_code=202)
def evaluate_model(body: Evaluation):
    rows = store.events(body.spec.model, "model", 1)
    if not rows or rows[0]["payload"].get("objective") != body.spec.objective:
        raise HTTPException(422, "Unknown or incompatible model")
    try:
        return {"id": store.submit(body.spec)}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/control/research")
def research_control(body: ResearchControl):
    from balatro_lab.autonomy import control

    try:
        return control(body.action)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/control/autonomy")
def set_autonomy(body: Autonomy):
    from balatro_lab.worker import schedule

    schedule(body.spec if body.enabled else None)
    return {"enabled": body.enabled}


@router.post("/control/jobs/{job}/stop")
def stop_job(job: int):
    try:
        store.cancel(job)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"id": job}


@router.post("/control/jobs/{job}/priority")
def set_priority(job: int, body: Priority):
    with store.db() as c:
        changed = c.execute(
            "update jobs set priority=? where id=? and status='queued'",
            (body.priority, job),
        ).rowcount
        if not changed:
            raise HTTPException(409, "Only queued experiments can be reprioritized")
        store.record(c, job, "priority", {"priority": body.priority})
    return {"id": job, "priority": body.priority}
