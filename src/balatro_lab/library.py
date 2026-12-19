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
    "study_tests",
    "review_request",
    "model",
    "results",
    "usage",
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
    terms = re.findall(r"[a-zA-Z0-9_]{2,}", query)[:12]
    if not terms or not (store.HOME / "library.db").exists():
        return []
    with closing(index()) as db, store.read() as ledger:
        rows = db.execute(
            """select ref,job,category,snippet(docs,3,'','',' … ',48) text from docs
            where docs match ? and (?=0 or job is null) order by rank limit ?""",
            (" OR ".join('"' + t + '"' for t in terms), int(local), limit * 3),
        )
        output = []
        for row in rows:
            if (
                row["job"]
                and not ledger.execute(
                    "select 1 from jobs j where id=? and " + records.DEVELOPMENT,
                    (row["job"],),
                ).fetchone()
            ):
                continue
            output.append(dict(row) | {"text": row["text"][:720]})
            if len(output) == limit:
                break
        return output
