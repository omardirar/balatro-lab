"""Read models for the operator. No training or evaluation is invoked here."""

import json
import re
import time
from typing import get_args

from . import store

DECKS = get_args(store.Spec.model_fields["deck"].annotation)
STAKES = ("White", "Red", "Green", "Black", "Blue", "Purple", "Orange", "Gold")
COHORTS = ("development", "adaptive", "heldout", "qualification")
GATES = (
    "gate_plan",
    "confirmation_forecast",
    "gate_feasibility",
    "gate_comparison",
    "gate_confirmation",
    "gate_transfer",
    "gate_decision",
    "activation",
    "promotion",
    "rollback",
    "attribution",
    "lineage",
    "canary",
    "reference_result",
)
SUMMARY_KINDS = (
    *GATES,
    "review_error",
    "study_design",
    "study_review",
    "study_result",
    "assessment",
    "study_protocol",
    "dependency",
    "review_request",
    "withdrawn",
    "incumbent",
    "proposal",
    "direction",
    "protocol",
    "results",
    "finding",
    "done",
    "checkpoint",
    "dataset",
    "model",
    "usage",
    "failed",
    "retry",
    "running",
    "regression",
    "transfer",
    "provenance",
)
ACTIVITY_KINDS = (
    *GATES,
    "gate_progress",
    "review_error",
    "study_design",
    "assessment",
    "source_request",
    "dependency",
    "study_review",
    "study_result",
    "trial_error",
    "implementation",
    "review_request",
    "queued",
    "running",
    "proposal",
    "regression",
    "model",
    "dataset",
    "checkpoint",
    "results",
    "finding",
    "failed",
    "retry",
    "cancelled",
    "done",
    "blocked",
    "resumed",
    "paused",
    "schedule",
    "direction",
    "research_control",
    "research_failure",
    "withdrawn",
    "priority",
)
# The only inputs eligible for automatic scientist records. A stray held-out event
# disqualifies the entire job even if the original job type was development.
DEVELOPMENT = """json_extract(j.spec,'$.kind') != 'final'
 and not exists (select 1 from events hidden where hidden.job=j.id
    and hidden.kind in ('protocol','results') and json_extract(hidden.payload,'$.split') is not 'development')"""


def cohort(spec, protocol):
    if spec["kind"] == "final":
        return "qualification"
    if protocol.get("split") == "heldout":
        return "heldout"
    return "adaptive" if spec["kind"] == "cycle" else "development"


def public_error(text):
    last = next(
        (line for line in reversed(text.splitlines()) if line.strip()),
        "Unknown failure",
    )
    return re.sub(r"/(?:home|run|tmp|var)/[^\s:]+", "[local path]", last)[:400]


def fields(c, job):
    rows = c.execute(
        """select e.id,kind,payload,created from events e
        join (select max(id) id from events where job=? group by kind) x on x.id=e.id
        order by e.id desc""",
        (job,),
    ).fetchall()
    data = {
        r["kind"]: json.loads(r["payload"]) for r in rows if r["kind"] in SUMMARY_KINDS
    }
    last = rows[0]
    latest = {
        "stage": last["kind"],
        "at": last["created"],
        "progress": json.loads(last["payload"]).get("progress"),
    }
    return data, latest


def summarize(c, job, detail=False):
    spec = json.loads(job["spec"])
    data, latest = fields(c, job["id"])
    proposal = data.get("proposal", data.get("study_design", {}))
    protocol = data.get("protocol", {})
    result = data.get("results")
    decision = data.get("study_review", {}).get("disposition")
    group = cohort(spec, protocol)
    if result and job["status"] == "done":
        if group == "adaptive":
            decision = (
                "retained"
                if data.get("finding", {}).get("retained") and result["retain"]
                else "rejected"
                if result["regression"]
                else "inconclusive"
            )
            if "withdrawn" in data:
                decision = "withdrawn"
            elif result.get("transfer", {}).get("passed") is False:
                decision = "transfer rejected"
            elif protocol.get("replication"):
                decision = "replication only"
        elif group == "qualification":
            decision = "evaluated"
        else:
            decision = "evaluated"
    host = data.get("gate_decision", {})
    outcome = result or data.get("study_result", {})
    if host:
        decision = data.get("activation", {}).get("status", host.get("reason"))
    if outcome.get("failed"):
        decision = "implementation failed"
    if "withdrawn" in data:
        decision = "withdrawn"
    info = {
        "id": job["id"],
        "spec": spec,
        "status": job["status"],
        "priority": job["priority"],
        "due": job["due"],
        "attempt": job["attempt"],
        "created": job["created"],
        "latest": latest,
        "cohort": group,
        "hypothesis": proposal.get("hypothesis"),
        "decision": decision,
        "protocol": {k: v for k, v in protocol.items() if k != "seeds"},
        "results": result,
        "seconds": data.get("done", {}).get(
            "seconds", data.get("usage", {}).get("seconds")
        ),
        "usage": data.get("usage"),
        "model": data.get("model"),
        "checkpoint": data.get("checkpoint"),
        "error": public_error(data["failed"]["error"]) if data.get("failed") else None,
    }
    if detail:
        info["gates"] = {k: v for k, v in data.items() if k in GATES}
        info["review_error"] = data.get("review_error")
        if spec["kind"] == "prototype" and group == "development":
            info["study"] = {
                k: data[k]
                for k in (
                    "study_design",
                    "assessment",
                    "study_review",
                    "study_result",
                    "study_protocol",
                    "dependency",
                    "review_request",
                )
                if k in data
            }
            info["study"]["branches"] = [
                json.loads(r[0])
                for r in c.execute(
                    "select payload from events where job=? and kind glob 'branch_[0-3]' order by id",
                    (job["id"],),
                )
            ]
            info["study"]["sources"] = [
                json.loads(r[0])
                for r in c.execute(
                    "select payload from events where job=? and kind='source_read' order by id",
                    (job["id"],),
                )
            ]
            info["study"]["attempts"] = [
                json.loads(r[0])
                for r in c.execute(
                    "select payload from events where job=? and kind in ('implementation','trial_error') order by id",
                    (job["id"],),
                )
            ]
        info["direction"] = data.get("direction")
        info["parent_model"] = data.get("incumbent", {}).get("job")
        info["dataset"] = data.get("dataset")
        info["finding"] = data.get("finding") if group == "adaptive" else None
        info["source"] = data.get("provenance")
        info["regression_passed"] = data.get("regression", {}).get("passed")
        info["proposal"] = proposal or None
        info["training"] = [
            json.loads(row[0])
            for row in c.execute(
                "select payload from events where job=? and kind='checkpoint' order by id limit 100",
                (job["id"],),
            )
        ]
        if group in ("development", "adaptive"):
            match = outcome.get("match")
            if not outcome and job["status"] in ("queued", "running"):
                # Show the current match while it runs, never an abandoned attempt.
                row = c.execute(
                    """select json_extract(e.payload,'$.match') from events e
                    where e.job=? and e.kind in ('game','study_game')
                    and e.id>coalesce((select max(id) from events where job=e.job and kind='trial_error'),0)
                    order by e.id desc limit 1""",
                    (job["id"],),
                ).fetchone()
                match = row[0] if row else None
            info["games"] = [
                {
                    "event": row["id"],
                    **{
                        k: v
                        for k, v in json.loads(row["payload"]).items()
                        if k != "actions"
                    },
                }
                for row in c.execute(
                    """select id,payload from events where job=? and kind in ('game','study_game')
                    and json_extract(payload,'$.match') is ?
                    and (?=0 or not exists(select 1 from events t where t.job=? and t.kind='trial_error'))
                    order by id""",
                    (
                        job["id"],
                        match,
                        not match,
                        job["id"],
                    ),
                )
            ]
            info["seeds"] = protocol.get("seeds", [])
    return info


def compact_summary(c, job):
    spec = json.loads(job["spec"])
    row = c.execute(
        """select json_extract(payload,'$.hypothesis') from events
        where job=? and kind in ('proposal','study_design') order by id desc limit 1""",
        (job["id"],),
    ).fetchone()
    protocol = c.execute(
        """select json_extract(payload,'$.split') from events
        where job=? and kind='protocol' order by id desc limit 1""",
        (job["id"],),
    ).fetchone()
    return {
        "id": job["id"],
        "created": job["created"],
        "status": job["status"],
        "spec": spec,
        "hypothesis": row[0] if row else None,
        "cohort": cohort(spec, {"split": protocol[0] if protocol else None}),
    }


def page(
    *,
    before=None,
    limit=20,
    query="",
    deck=None,
    stake=None,
    objective=None,
    status=None,
    kind=None,
    active=False,
    compact=False,
):
    where = ["(? is null or j.id<?)"]
    args = [before, before]
    for field, value in (
        ("deck", deck),
        ("stake", stake),
        ("objective", objective),
        ("kind", kind),
    ):
        if value is not None:
            where.append(f"json_extract(j.spec,'$.{field}')=?")
            args.append(value)
    if status:
        where.append("j.status=?")
        args.append(status)
    if active:
        where.append("j.status in ('queued','running')")
    if query:
        where.append("""(j.id=? or instr(lower(j.spec),lower(?))>0 or exists
        (select 1 from events where job=j.id and kind in ('proposal','study_design') and instr(lower(json_extract(payload,'$.hypothesis')),lower(?))>0))""")
        args.extend([query.lstrip("#"), query, query])
    with store.read() as c:
        rows = c.execute(
            "select j.* from jobs j where "
            + " and ".join(where)
            + " order by j.id desc limit ?",
            (*args, limit + 1),
        ).fetchall()
        return {
            "items": [
                (compact_summary if compact else summarize)(c, r) for r in rows[:limit]
            ],
            "before": rows[limit - 1]["id"] if len(rows) > limit else None,
        }


def detail(job):
    with store.read() as c:
        row = c.execute("select * from jobs where id=?", (job,)).fetchone()
        return summarize(c, row, True) if row else None


def event_page(job=None, before=None, limit=20, kind=None, event=None):
    where = ["(? is null or e.id<?)"]
    args = [before, before]
    if job is not None:
        where.append("e.job=?")
        args.append(job)
    else:
        where.append("e.kind in (" + ",".join("?" for _ in ACTIVITY_KINDS) + ")")
        args.extend(ACTIVITY_KINDS)
    if kind:
        where.append("e.kind=?")
        args.append(kind)
    if event is not None:
        where.append("e.id=?")
        args.append(event)
    # Final aggregates are visible only in their dedicated experiment and matrix.
    where.append("(j.id is null or (" + DEVELOPMENT + "))")
    query = """select e.*,j.spec,j.status from events e left join jobs j on j.id=e.job where """
    with store.read() as c:
        rows = c.execute(
            query + " and ".join(where) + " order by e.id desc limit ?",
            (*args, limit + 1),
        ).fetchall()
    result = []
    for row in rows[:limit]:
        data = json.loads(row["payload"])
        event_kind = row["kind"]
        if event_kind in ("prompt", "reply", "process", "pair_manifest", "selfplay"):
            data = {"private": True, "digest": data.get("digest")}
        elif event_kind in ("failed", "retry", "paused"):
            data = {**data, "error": public_error(data["error"])}
        elif event_kind == "regression":
            data = {"passed": data["passed"]}
        spec = json.loads(row["spec"]) if row["spec"] else {}
        result.append({**dict(row), "spec": spec, "payload": data})
    return {
        "items": result,
        "before": rows[limit - 1]["id"] if len(rows) > limit else None,
    }


def completed(c, objective=None, since=None, development_only=False):
    """Most recent complete result per run. Never pool adaptive data across policies."""
    where = [
        "j.status='done'",
        """((e.kind='results' and json_extract(j.spec,'$.kind')!='prototype')
          or (e.kind='study_result' and json_extract(j.spec,'$.kind')='prototype'))""",
        "e.id=(select max(id) from events where job=j.id and kind=e.kind)",
    ]
    args = []
    if development_only:
        where.append(DEVELOPMENT)
    if objective:
        where.append("json_extract(j.spec,'$.objective')=?")
        args.append(objective)
    if since is not None:
        where.append("e.created>=?")
        args.append(since)
    query = """select j.id,j.spec,e.payload,e.created,e.kind,
            (exists(select 1 from events where job=j.id and kind='promotion')
            and not exists(select 1 from events where job=j.id and kind='withdrawn')) promoted,
           (select payload from events where job=j.id and kind in ('protocol','study_protocol') order by id desc limit 1) protocol
           from events e join jobs j on j.id=e.job where """
    for row in c.execute(query + " and ".join(where) + " order by e.id desc", args):
        spec = json.loads(row["spec"])
        protocol = json.loads(row["protocol"] or "{}")
        result = json.loads(row["payload"])
        if row["kind"] == "study_result":
            if (
                spec["kind"] != "prototype"
                or result.get("failed")
                or result.get("metric") not in ("won", "ante")
            ):
                continue
            if protocol.get("split") not in ("development", "development_replication"):
                continue
            if (
                not isinstance(result.get("candidate"), dict)
                or "win_rate" not in result["candidate"]
            ):
                continue
            protocol["split"] = result["split"] = "development"
        if protocol.get("split") != result.get("split") or result.get("split") not in (
            "heldout",
            "development",
        ):
            continue
        if (spec["kind"] == "final") != (result["split"] == "heldout") and spec[
            "kind"
        ] != "benchmark":
            continue
        sample = result["candidate"]
        yield {
            "job": row["id"],
            "deck": spec["deck"],
            "stake": spec["stake"],
            "objective": spec["objective"],
            "cohort": cohort(spec, protocol),
            "model": protocol.get("model"),
            "at": row["created"],
            "version": protocol.get("version"),
            "n": sample["n"],
            "wins": sample["wins"],
            "win_rate": sample["win_rate"],
            "ci95": sample["ci95"],
            "mean_ante": sample["mean_ante"],
            "max_ante": sample["max_ante"],
            "peak": sample["peak"],
            "mean_score": sample["mean_score"],
            "delta": result["delta"],
            "regression": result["regression"],
            "sign_p": result["sign_p"],
            "direction": "regression"
            if result["regression"]
            else "improvement"
            if result.get("retain") or row["promoted"]
            else "inconclusive",
        }


def matrix(group, objective):
    from .incumbent import selected

    incumbent = selected(objective)
    screened = {}
    if incumbent and group == "adaptive":
        for event in store.events(incumbent["job"], "transfer", 120):
            item = event["payload"]
            screened[item["deck"], item["stake"]] = item["results"]["candidate"]
        if incumbent.get("id"):
            with store.read() as conn:
                for row in conn.execute(
                    "select payload from events where job=? and kind glob 'screen_*'",
                    (incumbent["job"],),
                ):
                    item = json.loads(row[0])
                    screened[item["deck"], item["stake"]] = item["results"]["candidate"]
    cells = {}
    trends = {}
    with store.read() as c:
        for measured in completed(c, objective):
            if measured["cohort"] == group:
                key = (measured["deck"], measured["stake"])
                cells.setdefault(key, measured)
                trend = trends.setdefault(key, [])
                if len(trend) < 8:
                    trend.append(
                        {
                            k: measured[k]
                            for k in ("job", "n", "win_rate", "mean_ante", "at")
                        }
                    )
    return {
        "cohort": group,
        "incumbent": incumbent,
        "objective": objective,
        "decks": DECKS,
        "stakes": STAKES,
        "cells": [
            {
                "deck": deck,
                "stake": i,
                "sample": cells.get((deck, i)),
                "screen": screened.get((deck, i)),
                "trend": trends.get((deck, i), []),
            }
            for deck in DECKS
            for i in range(1, 9)
        ],
        "measured": len(cells),
    }


def weakest(rows, n=5):
    latest = {}
    for r in rows:
        if r["objective"] == "gold":
            latest.setdefault((r["deck"], r["stake"], r["cohort"]), r)
    return sorted(
        latest.values(), key=lambda v: (v["win_rate"], v["mean_ante"], -v["n"])
    )[:n]


def outcomes(c, *, since=0, limit=100, planned=False):
    """One host interpretation for both kinds of development experiment."""
    conditions = " and d.id is not null" if planned else ""
    rows = c.execute(
        """select j.id,j.status,j.created,j.spec,d.payload direction,r.payload result,
        v.payload review, a.payload activation,g.payload gate,w.id withdrawn,
        f.payload failure,b.payload confirmation,
        (select count(*) from events u where u.job=j.id and u.kind='source_read') sources,
        (select sum(json_extract(u.payload,'$.seconds')) from events u where u.job=j.id and u.kind='usage') seconds
        from jobs j left join events d on d.job=j.id and d.kind='direction'
        left join events r on r.job=j.id and r.kind=case when json_extract(j.spec,'$.kind')='prototype'
        then 'study_result' else 'results' end
        left join events v on v.job=j.id and v.kind in ('finding','study_review')
        left join events a on a.job=j.id and a.kind='activation'
        left join events g on g.job=j.id and g.kind='gate_decision'
        left join events w on w.job=j.id and w.kind='withdrawn'
        left join events f on f.job=j.id and f.kind='failed'
        left join events b on b.job=j.id and b.kind='gate_confirmation'
        where json_extract(j.spec,'$.kind') in ('prototype','cycle','train','benchmark')
        and not exists(select 1 from events watch where watch.job=j.id and watch.kind='watch')
        and coalesce((select max(created) from events where job=j.id and kind in ('done','failed')),j.created)>=?
        and """
        + DEVELOPMENT
        + conditions
        + " order by j.id desc limit ?",
        (since, limit),
    )
    for row in rows:
        r, d, v, a, g, b, f = [
            json.loads(row[key] or "{}")
            for key in (
                "result",
                "direction",
                "review",
                "activation",
                "gate",
                "confirmation",
                "failure",
            )
        ]
        status = row["status"]
        failed = status == "failed" or bool(r.get("failed"))
        runtime = bool(r.get("speedup"))
        state = "failed" if failed else status
        effect = "unmeasured"
        lifecycle = (
            "withdrawn" if row["withdrawn"] else a.get("status", g.get("reason"))
        )
        if state == "done" and r:
            effect = (
                "runtime"
                if runtime
                else "regression"
                if r.get("regression")
                else "improvement"
                if (lifecycle == "promoted" or r.get("retain"))
                else "uncertain"
            )
        measured = {
            k: r.get(k)
            for k in (
                "metric",
                "delta",
                "delta_ci95",
                "reviewable",
                "speedup",
                "sign_p",
                "different_traces",
            )
        }
        for side in ("baseline", "candidate"):
            arm = r.get(side)
            if isinstance(arm, dict):
                measured[side + "_wins"] = arm.get("wins")
                measured[side + "_mean_ante"] = arm.get("mean_ante")
                measured["games"] = arm.get("n")
        search = r.get("search", {})
        spec = json.loads(row["spec"])
        measured.update(
            better=r.get("better"),
            worse=r.get("worse"),
            ties=measured["games"] - r["better"] - r["worse"]
            if measured.get("games") and "better" in r and "worse" in r
            else None,
            algorithm=search.get("algorithm"),
            search_nodes=search.get("nodes"),
            search_nodes_per_decision=search.get("nodes_per_decision"),
            search_seconds=search.get("seconds"),
            adjusted_p=r.get("multiplicity", {}).get("adjusted_p"),
            confirmation_delta=b.get("delta"),
            confirmation_adjusted_p=b.get("adjusted_p"),
        )
        if failed:
            measured = {}
        yield {
            "job": row["id"],
            "objective": spec["objective"],
            "deck": spec["deck"],
            "stake": spec["stake"],
            "status": state,
            "process": status,
            "effect": effect,
            "lifecycle": lifecycle,
            "measured": measured,
            "seconds": row["seconds"],
            "sources": row["sources"],
            "failure": public_error(
                f.get("error") or "Implementation attempts exhausted"
            )
            if failed
            else None,
            "interpretation": v.get("conclusion"),
            "next_hypothesis": v.get("next_hypothesis"),
            **{
                k: d.get(k)
                for k in (
                    "family",
                    "stage",
                    "subtrack",
                    "question",
                    "hypothesis",
                    "prior_difference",
                )
            },
        }


def recap(c, since):
    from .incumbent import policy

    items = list(outcomes(c, since=since, limit=-1))
    measured = [
        r for r in items if r["status"] == "done" and r["measured"].get("metric")
    ]
    return {
        "auto": policy(c),
        "attempted": len(items),
        "measured": len(measured),
        "failed": sum(r["status"] == "failed" for r in items),
        "runtime": sum(r["effect"] == "runtime" for r in items),
        "promotions": c.execute(
            "select count(*) from events where kind='promotion' and created>=?",
            (since,),
        ).fetchone()[0],
        "rollbacks": c.execute(
            "select count(*) from events where kind='rollback' and created>=?", (since,)
        ).fetchone()[0],
        "hours": round(sum(r["seconds"] or 0 for r in items) / 3600, 2),
        "latest": next((r for r in items if r["status"] in ("done", "failed")), None),
        "last_change": next(
            (
                dict(r)
                for r in c.execute("""select job,kind,created from events
                  where kind in ('promotion','rollback','withdrawn') order by id desc limit 1""")
            ),
            None,
        ),
    }


def reference_history(c):
    """Use only completed monitoring jobs with the same fixed reference and runtime."""
    by_objective = {"gold": [], "endless": []}
    for row in c.execute(
        """select e.job,e.created,e.payload from events e join jobs j on e.job=j.id
        where e.kind='reference_result' and j.status='done' and """
        + DEVELOPMENT
        + " order by e.id desc limit 100"
    ):
        data = json.loads(row["payload"])
        series = by_objective[data["objective"]]
        if series and series[0]["reference"] != data["reference"]:
            continue
        result = data["results"]
        series.append(
            {
                "job": data["player_job"],
                "monitor": row["job"],
                "n": result["candidate"]["n"],
                "at": row["created"],
                "reference": data["reference"],
                "delta": result["delta"],
                "ci95": result["delta_ci95"],
                "win_rate": result["candidate"]["win_rate"],
                "mean_ante": result["candidate"]["mean_ante"],
            }
        )
    return by_objective


def overview():
    from .autonomy import session
    from .incumbent import selected

    with store.read() as c:
        research = session(c)
        summary = recap(c, time.time() - 86400)
        reference = reference_history(c)
        schedule = c.execute("select schedule from control where id=1").fetchone()[0]
        last = c.execute(
            "select payload from events where kind='schedule' and payload!='{}' order by id desc limit 1"
        ).fetchone()
        rows = list(completed(c, development_only=True))
        latest = rows[0] if rows else None
        counts = dict(c.execute("select status,count(*) from jobs group by status"))
        retries = c.execute(
            "select count(*) from events where kind='retry'"
        ).fetchone()[0]
        incumbent = c.execute(
            """select j.id,e.payload from events e join jobs j on e.job=j.id
            where e.kind='finding' and j.status='done' and json_extract(j.spec,'$.kind')='cycle'
            and json_extract(e.payload,'$.retained')
            and not exists (select 1 from events w where w.job=j.id and w.kind='withdrawn')
            and """
            + DEVELOPMENT
            + " order by e.id desc limit 1"
        ).fetchone()
        active = [
            summarize(c, row)
            for row in c.execute(
                "select * from jobs where status in ('running','queued') order by status desc,priority desc,id limit 32"
            )
        ]
        players = {
            objective: selected(objective, c) for objective in ("gold", "endless")
        }
    return {
        "research": research,
        "recap": summary,
        "reference_history": reference,
        "universal_incumbents": players,
        "schedule": json.loads(schedule) if schedule else None,
        "previous": json.loads(last[0]) if last else None,
        "active": active,
        "counts": counts,
        "retries": retries,
        "regressions": sum(row["regression"] for row in rows),
        "latest": latest,
        "incumbent": players["gold"]
        or players["endless"]
        or (
            {"job": incumbent["id"], **json.loads(incumbent["payload"])}
            if incumbent
            else None
        ),
        "gold": next(
            (row for row in rows if row["objective"] == "gold" and row["stake"] == 8),
            None,
        ),
        "endless": next((row for row in rows if row["objective"] == "endless"), None),
        "weakest": weakest(rows),
        "recent": rows[:16],
        "decks": DECKS,
        "stakes": STAKES,
    }
