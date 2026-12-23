"""Single writer transactions. Task state is mutable, evidence is append-only."""

import json
import os
import shutil
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ROOT = Path(__file__).resolve().parents[2]
HOME = Path(os.environ.get("LAB_HOME", ROOT / "data")).resolve()


Deck = Literal[
    "red",
    "blue",
    "yellow",
    "green",
    "black",
    "magic",
    "nebula",
    "ghost",
    "abandoned",
    "checkered",
    "zodiac",
    "painted",
    "anaglyph",
    "plasma",
    "erratic",
]


class TrainingOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    representation: Literal["full", "mechanics"] = "full"
    loss: Literal["imitation", "ranking"] = "imitation"
    target: Literal["terminal", "progress", "continuation"] = "continuation"
    inference: Literal["combined", "policy", "value"] = "combined"


class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    kind: Literal["cycle", "benchmark", "train", "prototype", "final"] = "cycle"
    objective: Literal["gold", "endless"] = "gold"
    deck: Deck = "red"
    stake: int = Field(8, ge=1, le=8)
    games: int = Field(6, ge=2, le=128)
    workers: int = Field(2, ge=1, le=6)
    universal: bool = False
    training: TrainingOptions = Field(default_factory=TrainingOptions)
    architecture: Literal["shared", "adapters"] = "shared"
    epochs: int = Field(5, ge=1, le=100)
    lr: float = Field(0.003, ge=0.00001, le=0.05)
    device: Literal["auto", "cpu", "cuda"] = "auto"
    model: int | None = Field(None, gt=0)
    scenario: str = Field(default="", max_length=16, pattern="^[a-f0-9]*$")
    priority: int = Field(1, ge=0, le=5)
    after: int | None = Field(None, gt=0)
    delay: int = Field(0, ge=0, le=86400)
    retries: int = Field(1, ge=0, le=3)
    timeout: int = Field(1800, ge=30, le=86400)

    @model_validator(mode="after")
    def protocol(self):
        if self.kind == "final" and (self.games != 128 or self.stake != 8):
            raise ValueError("Final requires 128 games at stake 8")
        if self.kind in ("train", "cycle", "prototype") and self.model is not None:
            raise ValueError("Use benchmark to evaluate a model")
        return self


@contextmanager
def db():
    HOME.mkdir(exist_ok=True, parents=True)
    conn = sqlite3.connect(HOME / "research.db", timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            conn.execute("pragma foreign_keys=on")
            conn.execute("begin immediate")
            yield conn
    finally:
        conn.close()


@contextmanager
def read():
    """Read-only consistent snapshots without taking a writer reservation."""
    conn = sqlite3.connect(
        f"{(HOME / 'research.db').as_uri()}?mode=ro", uri=True, timeout=5
    )
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("pragma query_only=on")
        conn.execute("begin")
        yield conn
    finally:
        conn.close()


def init():
    with db() as c:
        version = c.execute("pragma user_version").fetchone()[0]
        if version > 2:
            raise RuntimeError("Newer schema")
        if version == 0:
            c.execute("""create table jobs(id integer primary key, spec text not null,
            status text default 'queued', priority int,parent int references jobs,
            due real,attempt int default 0, created real)""")
            c.execute("""create table events(id integer primary key, job int references jobs,
            kind text, payload text, created real)""")
            c.execute("create index history on events(job,kind)")
            for op in ("update", "delete"):
                c.execute(f"""create trigger immutable_{op} before {op} on events
                begin select raise(abort,'append only'); end""")
            c.execute(
                "create table control(id integer primary key, schedule text,heartbeat real)"
            )
            c.execute("insert into control values(1,null,0)")
            c.execute("pragma user_version=1")
        if version < 2:
            c.execute("""create table research_session(
                id integer primary key check(id=1), mode text not null, phase text not null,
                generation integer not null, job integer references jobs, plan text,
                failures integer not null, retry_at real not null, error text
            )""")
            c.execute(
                "insert into research_session values(1,'stopped','stopped',0,null,null,0,0,null)"
            )
            c.execute("pragma user_version=2")
        c.execute("create index if not exists event_feed on events(kind,id)")
        c.execute("create index if not exists event_job_cursor on events(job,id)")
        c.execute("create index if not exists job_status on jobs(status,id)")


def record(c, job, kind, data):
    return c.execute(
        "insert into events(job,kind,payload,created) values(?,?,?,?)",
        (job, kind, json.dumps(data, allow_nan=False), time.time()),
    ).lastrowid


def log(job, kind, **data):
    with db() as c:
        return record(c, job, kind, data)


def record_once(job, kind, **data):
    """Crash recovery must agree with the evidence already on disk."""
    with db() as c:
        row = c.execute(
            "select payload from events where job=? and kind=? order by id desc limit 1",
            (job, kind),
        ).fetchone()
        if row is None:
            record(c, job, kind, data)
        elif json.loads(row[0]) != json.loads(json.dumps(data, allow_nan=False)):
            raise ValueError(f"Recovered {kind} disagrees with recorded evidence")


def events(job=None, kind=None, limit=100, before=None):
    with read() as c:
        rows = c.execute(
            """select * from events where (? is null or job=?) and
        (? is null or kind=?) and (? is null or id<?) order by id desc limit ?""",
            (job, job, kind, kind, before, before, limit),
        ).fetchall()
    return [dict(dict(r), payload=json.loads(r["payload"])) for r in rows]


def enqueue(c, spec):
    if (
        c.execute(
            "select count(*) from jobs where status in ('queued','running')"
        ).fetchone()[0]
        >= 32
    ):
        raise ValueError("Queue full")
    if shutil.disk_usage(HOME).free < 1024**3:
        raise ValueError("Less than 1 GiB free. Research paused to protect evidence.")
    if (
        spec.after
        and not c.execute("select 1 from jobs where id=?", (spec.after,)).fetchone()
    ):
        raise ValueError("Missing dependency")
    job = c.execute(
        "insert into jobs(spec,priority,parent,due,created) values(?,?,?,?,?)",
        (
            spec.model_dump_json(),
            spec.priority,
            spec.after,
            time.time() + spec.delay,
            time.time(),
        ),
    ).lastrowid
    record(c, job, "queued", spec.model_dump())
    return job


def submit(spec):
    with db() as c:
        return enqueue(c, spec)


def cancel(job):
    with db() as c:
        if not c.execute(
            "update jobs set status='cancelled' where id=? and status in ('queued','running')",
            (job,),
        ).rowcount:
            raise ValueError("No active job")
        record(c, job, "cancelled", {})


def fail(c, row, error):
    failures = c.execute(
        "select count(*) from events where job=? and kind='retry'", (row["id"],)
    ).fetchone()[0]
    retry = failures < Spec.model_validate_json(row["spec"]).retries
    state = "queued" if retry else "failed"
    record(
        c,
        row["id"],
        "retry" if retry else "failed",
        {"error": error, "attempt": row["attempt"]},
    )
    c.execute(
        "update jobs set status=?,due=? where id=?",
        (state, time.time() + 2 ** (failures + 1), row["id"]),
    )
    if not retry:
        from . import autonomy, incumbent

        current = c.execute("select job,mode from research_session").fetchone()
        if current["job"] == row["id"] and current["mode"] == "running":
            autonomy.failure(c, error)
        watch = incumbent.latest(c, row["id"], "watch")
        if watch:
            incumbent.rollback(c, watch, "Monitoring failed after retries")
        c.execute("update control set schedule=null")


def recover():
    # Only under the worker lock.
    with db() as c:
        for row in c.execute("select * from jobs where status='running'").fetchall():
            fail(c, row, "Worker interrupted")


def claim():
    with db() as c:
        c.execute("update control set heartbeat=?", (time.time(),))
        for r in c.execute("""select id from jobs where status='queued' and parent in
            (select id from jobs where status in ('failed','cancelled','blocked'))""").fetchall():
            c.execute("update jobs set status='blocked' where id=?", tuple(r))
            record(c, r[0], "blocked", {})
        row = c.execute(
            """select * from jobs where status='queued' and due<=? and
          (not exists (select 1 from research_session s where s.job=jobs.id)
           or exists (select 1 from research_session s where s.job=jobs.id and s.mode='running')) and
          (parent is null or parent in (select id from jobs where status='done'))
          order by priority desc,id limit 1""",
            (time.time(),),
        ).fetchone()
        if not row:
            return
        if c.execute(
            "select 1 from research_session where job=?", (row["id"],)
        ).fetchone():
            from .autonomy import admission

            if not admission(c):
                return
        c.execute(
            "update jobs set status='running',attempt=attempt+1 where id=?",
            (row["id"],),
        )
        record(c, row["id"], "running", {"attempt": row["attempt"] + 1})
        return row["id"], Spec.model_validate_json(row["spec"])
