"""Append-only operator notebook. It has no authority over the research ledger."""

import json
import sqlite3
import time
from collections import Counter
from contextlib import contextmanager
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field

from . import records, store

Category = Literal[
    "Core game mechanics",
    "Deck-specific knowledge",
    "Stake-specific knowledge",
    "Joker synergies",
    "Strategic discoveries",
    "Economy knowledge",
    "Search discoveries",
    "Failed approaches",
    "Research hypotheses",
    "Open questions",
    "Current research direction",
]
CATEGORIES = get_args(Category)
LABELS = (
    "Verified fact",
    "Supported finding",
    "Hypothesis",
    "Inference",
    "Rejected claim",
)


class Annotation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    title: str = Field(min_length=2, max_length=120)
    description: str = Field(min_length=3, max_length=1500)
    category: Category
    label: Literal["Hypothesis", "Inference", "Rejected claim"]
    job: int | None = Field(None, ge=1, le=10**15)
    contradicts: int | None = Field(None, ge=1, le=10**15)
    corrects: int | None = Field(None, ge=1, le=10**15)


@contextmanager
def db(write=False):
    path = store.HOME / "notebook.db"
    conn = sqlite3.connect(
        path if write else f"{path.as_uri()}?mode=ro", uri=True, timeout=8
    )
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            if write:
                conn.execute("begin immediate")
            yield conn
    finally:
        conn.close()


def initialize():
    store.HOME.mkdir(parents=True, exist_ok=True)
    with db(True) as c:
        version = c.execute("pragma user_version").fetchone()[0]
        if version > 1:
            raise RuntimeError("Unknown notebook version")
        if version == 0:
            c.execute("""create table entries(id integer primary key,type text not null, job integer,
                payload text not null check(json_valid(payload)),created real not null,reference text unique)""")
            c.execute("create index entries_kind on entries(type,id)")
            c.execute("create index entries_job on entries(job,type)")
            for op in ("update", "delete"):
                c.execute(f"""create trigger immutable_{op} before {op} on entries
                    begin select raise(abort,'append only'); end""")
            c.execute("pragma user_version=1")


def append(c, kind, payload, job=None, reference=None, created=None):
    return c.execute(
        """insert into entries(type,payload,job,reference,created) values(?,?,?,?,?)
        on conflict(reference) do nothing returning id""",
        (
            kind,
            json.dumps(payload, allow_nan=False),
            job,
            reference,
            created or time.time(),
        ),
    ).fetchone()


def save(kind, payload):
    with db(True) as c:
        return append(c, kind, payload)[0]


def unpack(row):
    return {
        **json.loads(row["payload"]),
        "id": row["id"],
        "job": row["job"],
        "created": row["created"],
    }


def entries(
    kind,
    *,
    limit=15,
    before=None,
    thread=None,
    job=None,
    category=None,
    label=None,
    q="",
    deck=None,
    stake=None,
):
    conditions = ["type=?"]
    args = [kind]
    for clause, value in (
        ("id<?", before),
        ("job=?", job),
        ("json_extract(payload,'$.category')=?", category),
        ("json_extract(payload,'$.label')=?", label),
        ("json_extract(payload,'$.deck')=?", deck),
        ("json_extract(payload,'$.stake')=?", stake),
    ):
        if value is not None:
            conditions.append(clause)
            args.append(value)
    if thread is not None:
        conditions.append("""id in (
            with recursive ancestors(id,parent) as (
              select id,json_extract(payload,'$.corrects') from entries where id=? and type='memory'
              union select e.id,json_extract(e.payload,'$.corrects') from entries e join ancestors a on e.id=a.parent
            ), tree(id) as (
              select id from ancestors union select e.id from entries e join tree t
              on json_extract(e.payload,'$.corrects')=t.id where e.type='memory'
            ) select id from tree)""")
        args.append(thread)
    if q:
        conditions.append("instr(lower(payload),lower(?))>0")
        args.append(q)
    with db() as c:
        rows = c.execute(
            "select * from entries where "
            + " and ".join(conditions)
            + " order by id desc limit ?",
            (*args, limit + 1),
        ).fetchall()
    return {
        "items": [unpack(row) for row in rows[:limit]],
        "before": rows[limit - 1]["id"] if len(rows) > limit else None,
    }


def annotation(data):
    if not data.title.strip() or not data.description.strip():
        raise ValueError("Visible text required")
    job = data.job
    if data.corrects:
        with db() as c:
            prior = c.execute(
                "select job from entries where id=? and type='memory'", (data.corrects,)
            ).fetchone()
        if not prior or (job is not None and prior["job"] and job != prior["job"]):
            raise ValueError(
                "Correction must point to an existing entry and its source"
            )
        job = prior["job"] or job
    with store.read() as conn:
        for ref in (job, data.contradicts):
            if (
                ref is not None
                and not conn.execute(
                    "select 1 from jobs j where id=? and " + records.DEVELOPMENT, (ref,)
                ).fetchone()
            ):
                raise ValueError("Only development work may be referenced in memory")
    source = records.detail(job) if job else None
    if job and (not source or source["cohort"] not in ("adaptive", "development")):
        raise ValueError("Only development work may be referenced in memory")
    spec = source["spec"] if source else {}
    body = {
        **data.model_dump(exclude={"job"}),
        "deck": spec.get("deck"),
        "stake": spec.get("stake"),
        "objective": spec.get("objective"),
        "author": "operator",
        "confidence": "Operator assessment",
        "references": [f"Experiment #{job}"] if job else [],
    }
    with db(True) as c:
        return append(c, "memory", body, job)[0]


def research_context(deck=None, stake=None, limit=8):
    """Bound prompt memory and validate referenced development jobs again at read time."""
    if not (store.HOME / "notebook.db").exists():
        return []
    rows = entries("memory", deck=deck, stake=stake, limit=limit * 2)["items"]
    with store.read() as conn:
        allowed = {
            row[0]
            for row in conn.execute(
                "select j.id from jobs j where " + records.DEVELOPMENT
            )
        }
    return [
        {
            key: row.get(key)
            for key in (
                "id",
                "job",
                "category",
                "label",
                "title",
                "confidence",
                "corrects",
                "contradicts",
                "references",
            )
        }
        | {"description": row["description"][:350]}
        for row in rows
        if (row["job"] is None or row["job"] in allowed)
        and (row.get("contradicts") is None or row["contradicts"] in allowed)
    ][:limit]


def note_for(trial):
    spec = trial["spec"]
    if "study" in trial:
        study = trial["study"]
        measured = study.get("study_result", {})
        review = study.get("study_review", {})
        plan = trial.get("direction") or {}
        outcome = "No valid benchmark."
        if measured.get("speedup") and "positions" in measured:
            outcome = f"Median batch times on {measured['positions']} openings were {measured['baseline']} ns for baseline and {measured['candidate']} ns for candidate."
        elif measured.get("speedup"):
            outcome = f"Measured runtime speedup of {measured['speedup']:.3g}x."
        elif measured.get("metric") in ("won", "ante") and not measured.get("failed"):
            outcome = f"Paired {measured['metric']} difference {measured['delta']:+.4g} with {measured.get('test', 'sign')} test p = {measured.get('mean_p', measured['sign_p']):.4g}."
        return {
            "question": plan.get("question"),
            "motivation": plan.get("rationale"),
            "hypothesis": trial["hypothesis"],
            "deck": spec["deck"],
            "stake": spec["stake"],
            "objective": spec["objective"],
            "setup": study.get("study_protocol"),
            "status": "failed" if measured.get("failed") else trial["status"],
            "results": None,
            "decision": trial["decision"],
            "outcome": outcome,
            "worked": None,
            "failed": trial["error"]
            or ("Failed correctness checks" if measured.get("failed") else None),
            "learned": trial.get("decision") or "No activation decision.",
            "interpretation": review.get("conclusion"),
            "next": review.get("next_hypothesis"),
            "epochs": None,
            "technical": True,
        }
    result = trial["results"]
    finding = trial.get("finding") or {}
    direction = finding.get("direction") or {}
    metric = (
        "win probability through ante 8"
        if spec["objective"] == "gold"
        else "terminal ante"
    )
    outcome = "No complete paired measurement."
    worked = "No demonstrated improvement."
    failed = trial["error"] or "The candidate did not meet the promotion threshold."
    learning = "An incomplete experiment cannot establish a policy effect."
    if result:
        n = result["candidate"]["n"]
        tied = n - result["better"] - result["worse"]
        outcome = (
            f"{n} paired seeds. The candidate was better on {result['better']}, worse on {result['worse']} and tied on {tied}. "
            f"The primary paired difference was {result['delta']:+.4g}."
        )
        if trial["decision"] in ("retained", "promoted"):
            worked = "The candidate cleared the paired development gate."
            failed = "Independent qualification is still required."
        elif trial["protocol"].get("replication"):
            failed = "Replication records a new measurement. It does not change the incumbent."
        elif trial.get("gates", {}).get("gate_decision"):
            failed = trial["decision"]
        elif result.get("local_retain"):
            failed = (
                "The candidate had a negative cell in the universal transfer screen."
            )
        elif result.get("different_traces") == 0:
            failed = "The candidate did not change any action tapes."
        learning = (
            "The paired result supports a development improvement."
            if result["retain"] or trial["decision"] == "promoted"
            else "The candidate regressed on the paired development measure."
            if result["regression"]
            else "This sample is inconclusive about superiority."
        )
    return {
        "question": direction.get("question")
        or f"Can this policy improve {metric} on {spec['deck'].title()} at {records.STAKES[spec['stake'] - 1]} Stake?",
        "motivation": direction.get("rationale")
        or f"Compare {metric} against the current policy on the same development games.",
        "hypothesis": trial["hypothesis"],
        "deck": spec["deck"],
        "stake": spec["stake"],
        "objective": spec["objective"],
        "setup": {
            "pairs": spec["games"],
            "workers": spec["workers"],
            "tool": (trial["proposal"] or {}).get("tool"),
            "protocol": trial["protocol"],
        },
        "status": trial["status"],
        "results": result,
        "decision": trial["decision"],
        "outcome": outcome,
        "worked": worked,
        "failed": failed,
        "learned": learning,
        "interpretation": finding.get("conclusion"),
        "next": finding.get("next_hypothesis"),
        "epochs": (trial["model"] or {}).get("epoch"),
    }


def memories(note):
    if note["hypothesis"]:
        yield (
            "Research hypotheses",
            "Hypothesis",
            "Qwen proposal",
            note["hypothesis"],
            "Untested claim at proposal time",
            "Qwen",
            "proposal",
        )
    if note.get("technical"):
        yield (
            "Failed approaches"
            if note["failed"] or note["decision"] == "reject"
            else "Search discoveries",
            "Verified fact",
            "Technical measurement",
            note["outcome"],
            "Scope limited to recorded inputs",
            "host",
            "study_result",
        )
    if note["results"]:
        result = note["results"]
        trial = result["candidate"]
        ci = trial["ci95"]
        bounds = f"Wilson 95% interval {ci[0]:.1%} to {ci[1]:.1%} for wins. Paired sign test p = {result['sign_p']:.4g}."
        yield (
            "Search discoveries",
            "Verified fact",
            f"{trial['wins']} wins in {trial['n']} development games",
            note["outcome"],
            bounds,
            "host",
            "results",
        )
        if result["retain"] or result["regression"]:
            yield (
                "Strategic discoveries" if result["retain"] else "Failed approaches",
                "Supported finding" if result["retain"] else "Rejected claim",
                note["learned"],
                note["outcome"],
                bounds,
                "host",
                "results",
            )
    if note["status"] != "done" or note["decision"] == "rejected":
        yield (
            "Failed approaches",
            "Verified fact",
            "No promotion",
            note["failed"],
            "Recorded decision only. Strategy quality remains separate.",
            "host",
            "results" if note["results"] else note["status"],
        )
    if note["interpretation"]:
        yield (
            "Current research direction",
            "Inference",
            "Scientist interpretation",
            note["interpretation"],
            "Unverified model interpretation",
            "Qwen",
            "study_review" if note.get("technical") else "finding",
        )
    if note["next"]:
        yield (
            "Open questions",
            "Hypothesis",
            "Proposed follow-up",
            note["next"],
            "Awaiting a separate trial",
            "Qwen",
            "study_review" if note.get("technical") else "finding",
        )


def sync_notes():
    # Read completed records first. Notebook and ledger never share a write transaction.
    with db() as c:
        saved = {
            r[0]
            for r in c.execute("select job from entries where type in ('note','idea')")
        }
    with store.read() as c:
        ids = [
            row[0]
            for row in c.execute(
                """select j.id from jobs j where json_extract(j.spec,'$.kind') in ('cycle','prototype')
            and j.status in ('done','failed','cancelled','blocked') and """
                + records.DEVELOPMENT
                + " order by j.id"
            )
            if row[0] not in saved
        ]
    for job in ids:
        trial = records.detail(job)
        note = note_for(trial)
        at = trial["latest"]["at"]
        common = {k: note[k] for k in ("deck", "stake", "objective")}
        with db(True) as c:
            if not append(c, "note", note, job, f"note/{job}", at):
                continue
            for i, (cat, label, title, desc, confidence, author, source) in enumerate(
                memories(note)
            ):
                append(
                    c,
                    "memory",
                    {
                        **common,
                        "title": title,
                        "description": desc,
                        "category": cat,
                        "label": label,
                        "confidence": confidence,
                        "author": author,
                        "references": [f"Experiment #{job}", source],
                    },
                    job,
                    f"cycle/{job}/{i}",
                    at,
                )
            if note.get("proposal"):
                proposal = note["proposal"]
                append(
                    c,
                    "idea",
                    {
                        **common,
                        "hypothesis": proposal.get("hypothesis"),
                        "tool": proposal.get("tool"),
                        "status": "proposed",
                        "references": [f"Proposal in Experiment #{job}"],
                    },
                    job,
                    f"idea/{job}",
                    at,
                )


def digest_settings():
    settings = entries("settings", limit=1)["items"]
    return settings[0] if settings else {"enabled": True, "hours": 24}


def make_digest(*, manual=False):
    now = time.time()
    settings = digest_settings()
    period = settings["hours"] * 3600
    previous = entries("digest", limit=1)["items"]
    if not manual and (
        not settings["enabled"] or (previous and now - previous[0]["created"] < period)
    ):
        return None
    since = now - period
    with store.read() as c:
        completed = list(records.completed(c, since=since, development_only=True))
        events = c.execute(
            """select e.kind,e.job from events e join jobs j on e.job=j.id
            where e.created>=? and e.kind in ('failed','retry','checkpoint','model','cancelled','done','promotion','rollback','withdrawn') and """
            + records.DEVELOPMENT,
            (since,),
        ).fetchall()
        outcomes = list(records.outcomes(c, since=since, limit=-1))
        failures = sorted(
            {r["job"] for r in events if r["kind"] == "failed"}
            | {r["job"] for r in outcomes if r["status"] == "failed"}
        )
        session = c.execute(
            "select mode,phase,plan from research_session where id=1"
        ).fetchone()
        active = session["mode"] == "running"
        direction = json.loads(session["plan"]) if session["plan"] else None
    with db() as c:
        created = c.execute(
            "select count(*) from entries where type='memory' and created>=?", (since,)
        ).fetchone()[0]
        notes = [
            unpack(r)
            for r in c.execute(
                "select * from entries where type='note' and created>=? order by id desc limit 10",
                (since,),
            )
        ]
    next_idea = next(
        ({"job": n["job"], "text": n["next"]} for n in notes if n["next"]), None
    )
    counts = Counter(r["kind"] for r in events)
    data = {
        "from": since,
        "to": now,
        "hours": settings["hours"],
        "manual": manual,
        "counts": dict(counts),
        "failures": failures,
        "runs": sum(
            r["status"] == "done" and bool(r["measured"].get("metric"))
            for r in outcomes
        ),
        "attempted": len(outcomes),
        "runtime": sum(r["effect"] == "runtime" for r in outcomes),
        "promoted": [e["job"] for e in events if e["kind"] == "promotion"],
        "rolled_back": [e["job"] for e in events if e["kind"] == "rollback"],
        "changes": completed[:20],
        "weakest": records.weakest(completed),
        "supported": [r["job"] for r in completed if r["direction"] == "improvement"],
        "regressions": [r["job"] for r in completed if r["regression"]],
        "memory": created,
        "research": {"phase": session["phase"], "direction": direction},
        "next": next_idea,
        "questions": [{"job": n["job"], "text": n["next"]} for n in notes if n["next"]],
        "attention": (["Review failed experiments."] if failures else [])
        + ([] if active else [f"Research session is {session['mode']}."]),
    }
    with db(True) as c:
        if not manual:
            last = c.execute(
                "select max(created) from entries where type='digest'"
            ).fetchone()[0]
            if last and now - last < period:
                return None
        return append(c, "digest", data, created=now)[0]


def maintain():
    sync_notes()
    make_digest()
