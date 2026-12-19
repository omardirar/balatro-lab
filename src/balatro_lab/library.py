"""Disposable FTS index. Rebuildable from versioned sources and the immutable ledger."""

import json
import re
import sqlite3
from contextlib import closing

from . import records, store
from .artifacts import sha

KINDS = (
    "proposal",
    "direction",
    "finding",
    "study_design",
    "assessment",
    "study_review",
    "study_result",
    "implementation",
    "trial_error",
    "failed",
    "source_read",
    "dependency",
    "study_protocol",
    "dependency_error",
    "review_request",
    "model",
    "results",
    "usage",
    "idea",
)


def index():
    db = sqlite3.connect(store.HOME / "library.db", timeout=10)
    db.row_factory = sqlite3.Row
    db.execute(
        "create virtual table if not exists docs using fts5(ref unindexed,job unindexed,category,body)"
    )
    db.execute("create table if not exists indexed(ref text primary key,digest text)")
    return db


def sync():
    with closing(index()) as db, db, store.read() as ledger:
        seen = dict(db.execute("select * from indexed"))
        for path in [
            *sorted((store.ROOT / "src/balatro_lab").glob("*.py")),
            *sorted((store.ROOT / "docs").glob("*.md")),
        ]:
            if path.suffix == ".md" and path.name not in (
                "SCIENTIST.md",
                "RESEARCH_CHARTER.md",
                "RESEARCH_PLATFORM.md",
                "RESEARCH_PORTFOLIO.md",
            ):
                continue
            body = path.read_text()
            digest = sha(body.encode())
            ref = str(path.relative_to(store.ROOT))
            if seen.get(ref) == digest:
                continue
            db.execute("delete from docs where ref glob ?", (ref + ":*",))
            lines = body.splitlines()
            for i in range(0, len(lines), 24):
                db.execute(
                    "insert into docs values(?,null,'local source',?)",
                    (f"{ref}:{i + 1}@{digest[:12]}", "\n".join(lines[i : i + 28])),
                )
            db.execute("insert or replace into indexed values(?,?)", (ref, digest))
        cursor = int(seen.get("cursor", 0))
        rows = ledger.execute(
            "select e.id,e.kind,e.payload,e.job from events e join jobs j on j.id=e.job where e.id>? and e.kind in ("
            + ",".join("?" for _ in KINDS)
            + ") and "
            + records.DEVELOPMENT
            + " order by e.id",
            (cursor, *KINDS),
        )
        for row in rows:
            ref = f"experiment/{row['job']}/event/{row['id']}"
            payload = json.loads(row["payload"])
            if row["kind"] == "failed":
                payload = {"error": records.public_error(payload.get("error", ""))}
            if row["kind"] == "source_read":
                ref += " " + str(payload.get("url", ""))
            db.execute(
                "insert into docs values(?,?,?,?)",
                (
                    ref,
                    row["job"],
                    row["kind"],
                    json.dumps(payload, ensure_ascii=False)[:16000],
                ),
            )
        db.execute(
            "insert or replace into indexed values('cursor',?)",
            (ledger.execute("select coalesce(max(id),0) from events").fetchone()[0],),
        )


def search(query, limit=6, *, local=False):
    terms = re.findall(r"[a-zA-Z0-9_]{2,}", query)[:24]
    terms = [
        t
        for t in terms
        if t.lower()
        not in {
            "the",
            "can",
            "of",
            "on",
            "in",
            "for",
            "and",
            "or",
            "to",
            "is",
            "it",
            "are",
            "if",
            "with",
            "an",
            "be",
        }
    ]
    if not terms or not (store.HOME / "library.db").exists():
        return []
    with closing(index()) as db, store.read() as ledger:
        direct = []
        for module, symbol in re.findall(r"\b([a-z_]+)\.([a-z_]+)\b", query.lower()):
            if symbol == "py":
                continue
            hit = db.execute(
                "select ref,job,category,body text from docs where job is null and ref glob ? and instr(body,?)>0 limit 1",
                (f"src/balatro_lab/{module}.py:*", "def " + symbol + "("),
            ).fetchone()
            if hit:
                start = hit["text"].find("def " + symbol + "(")
                direct.append(dict(hit) | {"text": hit["text"][start : start + 720]})
        if len(direct) >= limit:
            return direct[:limit]
        rows = db.execute(
            """select ref,job,category,snippet(docs,3,'','',' … ',48) text from docs
            where docs match ? and (?=0 or job is null) order by rank limit ?""",
            (" OR ".join('"' + t + '"' for t in terms), int(local), limit * 3),
        )
        output = direct
        for row in rows:
            if (
                row["job"]
                and not ledger.execute(
                    "select 1 from jobs j where id=? and " + records.DEVELOPMENT,
                    (row["job"],),
                ).fetchone()
            ):
                continue
            if any(item["ref"] == row["ref"] for item in direct):
                continue
            output.append(dict(row) | {"text": row["text"][:720]})
            if len(output) == limit:
                break
        return output


def programme(limit=8, before=None):
    """One row per study. Count technical outcomes separately from game wins."""
    with store.read() as db:
        rows = db.execute(
            """select j.id,j.status,j.created,
        json_extract(p.payload,'$.question') question,
        json_extract(d.payload,'$.track') track,
        json_extract(d.payload,'$.protocol') protocol,
        json_extract(d.payload,'$.language') language,
        json_extract(d.payload,'$.dependency') dependency,
        json_extract(r.payload,'$.disposition') disposition,
        json_extract(r.payload,'$.next_hypothesis') next,
        json_extract(r.payload,'$.conclusion') conclusion,
        json_extract(t.payload,'$.reviewable') reviewable,
        json_extract(t.payload,'$.failed') failed,
        (select sum(json_extract(u.payload,'$.seconds')) from events u where u.job=j.id and u.kind='usage') seconds
        from jobs j left join events p on p.job=j.id and p.kind='direction'
        left join events d on d.job=j.id and d.kind='study_design'
        left join events t on t.job=j.id and t.kind='study_result'
        left join events r on r.job=j.id and r.kind='study_review'
        where json_extract(j.spec,'$.kind')='prototype' and """
            + records.DEVELOPMENT
            + " order by j.id desc"
        )
        tracks = {}
        questions = set()
        items = []
        for r in rows:
            key = r["track"] or "Unassigned"
            t = tracks.setdefault(
                key,
                {
                    "studies": 0,
                    "seconds": 0,
                    "failures": 0,
                    "reviewable": 0,
                    "repeated_questions": 0,
                },
            )
            t["studies"] += 1
            question = (r["question"] or "").strip().casefold()
            t["repeated_questions"] += int(question in questions)
            questions.add(question)
            t["seconds"] += round(r["seconds"] or 0, 1)
            t["failures"] += int(bool(r["failed"]) or r["status"] == "failed")
            t["reviewable"] += int(bool(r["reviewable"]))
            if len(items) <= limit and (not before or r["id"] < before):
                items.append(dict(r))
    return {
        "tracks": tracks,
        "items": items[:limit],
        "before": items[limit - 1]["id"] if len(items) > limit else None,
    }
