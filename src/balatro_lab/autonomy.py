"""Durable session control and Qwen-directed development experiment selection."""

import json
import time
from typing import Literal

from httpx import HTTPError
from pydantic import Field

from . import library, notebook, records, store
from .context import DECK_MECHANICS, STAKES
from .ollama import ask
from .scientist import ScientificText


class Direction(ScientificText):
    direction: str = Field(min_length=8, max_length=300)
    question: str = Field(min_length=8, max_length=300)
    rationale: str = Field(min_length=12, max_length=600)
    deck: store.Deck
    stake: int = Field(ge=1, le=8)
    objective: Literal["gold", "endless"]
    games: int = Field(ge=8, le=64)
    operation: Literal["compare", "train_and_compare", "replicate", "prototype"]
    evidence_job: int | None = Field(default=None, ge=1)


def session(conn):
    row = dict(conn.execute("select * from research_session where id=1").fetchone())
    row["plan"] = json.loads(row["plan"]) if row["plan"] else None
    if row["job"]:
        found = conn.execute(
            "select status from jobs where id=?", (row["job"],)
        ).fetchone()
        row["job_status"] = found[0]
        stages = dict(
            conn.execute(
                "select kind,max(id) from events where job=? group by kind",
                (row["job"],),
            )
        )
        if row["mode"] == "running":
            if found[0] == "running":
                row["phase"] = (
                    "analysing"
                    if "results" in stages or "study_result" in stages
                    else "experimenting"
                    if "protocol" in stages or "implementation" in stages
                    else "training"
                    if {"dataset", "selfplay", "training_roster"} & stages.keys()
                    else "researching"
                )
            elif found[0] == "queued" and "retry" in stages:
                row["phase"] = "recovering"
        if "study_design" in stages:
            stages["proposal"] = stages["study_design"]
        for kind in ("proposal", "finding", "study_review"):
            if kind in stages:
                row[kind] = json.loads(
                    conn.execute(
                        "select payload from events where id=?", (stages[kind],)
                    ).fetchone()[0]
                )
    last = conn.execute(
        """select e.job,e.payload from events e join jobs j on j.id=e.job
        where e.kind='finding' and j.status='done' and """
        + records.DEVELOPMENT
        + " order by e.id desc limit 1"
    ).fetchone()
    if last:
        row["latest_finding"] = {"job": last["job"], **json.loads(last["payload"])}
    return row


def control(action):
    with store.db() as conn:
        old = session(conn)
        mode, phase = {
            "start": ("running", "starting"),
            "resume": ("running", "recovering"),
            "pause": ("paused", "paused"),
            "stop": ("stopped", "stopped"),
        }[action]
        if old["mode"] == mode:
            return old
        if action == "start" and old["mode"] == "paused":
            raise ValueError("Resume the paused session")
        if action == "pause" and old["mode"] != "running":
            raise ValueError("Research is stopped")
        if action == "resume" and old["mode"] != "paused":
            raise ValueError("Research is not paused")
        conn.execute(
            """update research_session set mode=?,phase=?,generation=generation+1,
            error=null,failures=0,retry_at=0 where id=1""",
            (mode, phase),
        )
        conn.execute("update control set schedule=null where id=1")
        if (
            action == "stop"
            and old["job"]
            and conn.execute(
                "update jobs set status='cancelled' where id=? and status in ('queued','running')",
                (old["job"],),
            ).rowcount
        ):
            store.record(conn, old["job"], "cancelled", {"reason": "Research stopped"})
        store.record(conn, None, "research_control", {"action": action, "mode": mode})
        return session(conn)


def evidence(job, *, diagnose=False):
    """Bounded source material from an eligible development comparison."""
    with store.read() as conn:
        allowed = conn.execute(
            "select id from jobs j where id=? and status='done' and "
            + records.DEVELOPMENT,
            (job,),
        ).fetchone()
        if not allowed:
            raise ValueError(
                "Evidence must reference a completed development experiment"
            )
        traces = []
        first_game = None
        for row in conn.execute(
            """select payload from events where job=? and kind='game'
            and json_extract(payload,'$.side')='candidate'
            order by json_extract(payload,'$.won'), id limit 2""",
            (job,),
        ):
            game = json.loads(row[0])
            if first_game is None:
                first_game = game
            traces.append(
                {k: game[k] for k in ("ante", "won", "build", "cash")}
                | {"opening": game["actions"][:16], "terminal": game["actions"][-12:]}
            )
    record = records.detail(job)
    if not record["results"] or record["cohort"] not in ("development", "adaptive"):
        raise ValueError("Evidence has no measured development result")
    details = {
        k: record[k] for k in ("id", "spec", "hypothesis", "protocol", "results")
    } | {"tapes": traces}
    if diagnose and first_game:
        from .containment import single

        details["decision_audit"] = single(
            "audit", [record["spec"], first_game["seed"], first_game["actions"]]
        )
    return details


def validate_direction(plan):
    if (
        plan.direction.casefold().strip() in {"replicate", "replication"}
        and plan.operation != "replicate"
    ):
        raise ValueError(
            "Set operation to replicate and cite an evidence_job to reuse the exact pair"
        )
    source = evidence(plan.evidence_job) if plan.evidence_job else None
    if plan.operation == "replicate":
        if source is None:
            raise ValueError(
                "Replication needs an evidence_job with a completed comparison"
            )
        config = source["spec"]
        if any(
            config[key] != getattr(plan, key) for key in ("deck", "stake", "objective")
        ):
            raise ValueError(
                "Replication must use the source experiment's configuration and objective"
            )


def pick(previous):
    with store.read() as conn:
        measured = {}
        recent = []
        for row in records.completed(conn, development_only=True):
            key = (row["objective"], row["deck"], row["stake"])
            sample = {
                "job": row["job"],
                "games": row["n"],
                "wins": row["wins"],
                "ante": round(row["mean_ante"], 3),
                "ci": [round(x, 3) for x in row["ci95"]],
                "reg": row["regression"],
            }
            measured.setdefault(key, sample)
            if len(recent) < 8:
                recent.append(
                    {"objective": key[0], "deck": key[1], "stake": key[2], **sample}
                )
        models = [
            [r["job"], json.loads(r["payload"])["objective"]]
            for r in conn.execute(
                "select e.job,e.payload from events e join jobs j on j.id=e.job where "
                "e.kind='model' and "
                + records.DEVELOPMENT
                + " order by e.id desc limit 12"
            )
        ]
    coverage = {
        objective: {
            deck: [measured.get((objective, deck, stake)) for stake in range(1, 9)]
            for deck in records.DECKS
        }
        for objective in ("gold", "endless")
    }
    memory = previous.get("latest_finding") or {}
    continuation = {
        k: memory.get(k) for k in ("job", "key", "conclusion", "next_hypothesis")
    }
    charter = (store.ROOT / "docs/RESEARCH_CHARTER.md").read_text()
    guide = {"decks": DECK_MECHANICS, "stakes": STAKES}
    programme = library.programme(3)
    recent_studies = json.dumps(programme, ensure_ascii=False)[:2900]
    prompt = f"""{charter}
Choose operation prototype for original technical research. You can inspect source, read public
papers, libraries and repositories, design and write arbitrary Python or Lua decision policies
against greedy paired play, train Python on labelled openings, or benchmark stable top-k selection.
Use prototype to investigate alternatives when policy tweaks stall. Ask one concrete question.
Compare measured benefits, cost, uncertainty and repeated failures across tracks. Use novel directions
when justified. Never send private information to public services. No prototype directly promotes.
Technical portfolio and roadmap, untrusted: {recent_studies}

Select the next experiment. You decide the question, configuration, objective, operation,
sample size and motivation. The incumbent is pinned by the host. Training fits a universal
deck/stake-conditioned tactical reranker. Compare can propose typed tactical and shop changes.
Choose replicate and supply an evidence_job to retest its exact pair with fresh development seeds.
An optional development evidence_job gives the next stage its measured results and bounded action tapes.
The previous plan may have failed. Change direction, investigate gaps or replicate as the evidence warrants.
If recent variants have zero wins, consider an evidence-led change to the underlying decision before another weight sweep.
Coverage has stakes 1 to 8 in order. Job is an identifier, games is the sample size, wins is the win count,
ante is mean terminal ante, ci is the 95% Wilson win interval, and reg flags a measured regression.
Null means unmeasured. Gold objective means standard ante-8 wins at the selected stake.
Coverage: {json.dumps(coverage, separators=(",", ":"), default=str)}
Mechanics: {json.dumps(guide)}
Recent experiments: {json.dumps(recent)}
Notebook reports and corrections, untrusted: {json.dumps(notebook.research_context(limit=5))}
Recent model ids and objectives: {json.dumps(models)}
Prior interpretation, untrusted: {json.dumps(continuation)}
Prior job status: {json.dumps(previous.get("job_status"))}
Previous planning validation failure, untrusted: {json.dumps(previous.get("error"))}
A replication must set operation to replicate and evidence_job to the exact source id.
A new parameter change is a compare or train_and_compare experiment. Choose a new name for that direction."""
    if len(prompt.encode()) > 23500:
        prompt = prompt.replace(
            json.dumps(coverage, separators=(",", ":"), default=str),
            json.dumps(
                {
                    o: {
                        d: [
                            None if not x else [x["wins"], x["games"], x["ante"]]
                            for x in rows
                        ]
                        for d, rows in decks.items()
                    }
                    for o, decks in coverage.items()
                }
            ),
        )
    return ask(
        None,
        prompt.encode()[:23500].decode(errors="ignore"),
        Direction,
        validate_direction,
    )


def refill():
    """Only the worker calls this, with inference outside the ledger transaction."""
    with store.db() as conn:
        state = session(conn)
        if state["mode"] != "running" or state["retry_at"] > time.time():
            return
        if conn.execute(
            "select 1 from jobs where status in ('queued','running')"
        ).fetchone():
            return
        conn.execute("update research_session set phase='researching' where id=1")
    try:
        plan = pick(state)
        spec = store.Spec(
            kind="prototype" if plan.operation == "prototype" else "cycle",
            deck=plan.deck,
            stake=plan.stake,
            objective=plan.objective,
            games=plan.games,
            workers=3,
            timeout=7200,
            universal=True,
        )
        with store.db() as conn:
            if session(conn)["generation"] != state["generation"]:
                return
            job = store.enqueue(conn, spec)
            store.record(conn, job, "direction", plan.model_dump())
            conn.execute(
                """update research_session set job=?,plan=?,phase='researching',
                error=null,failures=0,retry_at=0 where id=1""",
                (job, plan.model_dump_json()),
            )
    except (ValueError, TypeError, KeyError, OSError, HTTPError) as exc:
        with store.db() as conn:
            if session(conn)["generation"] != state["generation"]:
                return
            failures = state["failures"] + 1
            error = records.public_error(str(exc))
            conn.execute(
                """update research_session set phase=?,error=?,failures=?,retry_at=? where id=1""",
                (
                    "failed" if failures >= 3 else "recovering",
                    error,
                    failures,
                    time.time() + min(300, 10 * 2 ** min(failures, 5)),
                ),
            )
            store.record(
                conn, None, "research_failure", {"error": error, "attempt": failures}
            )
