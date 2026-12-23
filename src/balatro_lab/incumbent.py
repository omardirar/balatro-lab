"""Host-owned development selection. A promotion is an append-only pointer change."""

import argparse
import json

from . import records, store


def policy(conn):
    row = conn.execute(
        "select payload from events where kind='promotion_mode' order by id desc limit 1"
    ).fetchone()
    return json.loads(row[0])["enabled"] if row else True


def selected(objective, conn=None):
    if conn is None:
        with store.read() as c:
            return selected(objective, c)
    # Preserve pre-migration winners only. New comparisons need an explicit promotion.
    row = conn.execute(
        """select j.id,e.kind,e.payload from events e join jobs j on j.id=e.job
        where j.status='done' and json_extract(j.spec,'$.universal')=1
        and json_extract(j.spec,'$.objective')=? and
        (e.kind='promotion' or (e.kind='results' and json_extract(j.spec,'$.kind')='cycle'
        and json_extract(e.payload,'$.retain')=1 and json_extract(e.payload,'$.transfer.passed')=1
        and not exists (select 1 from events m where m.job=j.id and m.kind='pair_manifest')))
        and not exists(select 1 from events w where w.job=j.id and w.kind='withdrawn') and """
        + records.DEVELOPMENT
        + " order by e.id desc limit 1",
        (objective,),
    ).fetchone()
    if not row:
        return {}
    if row["kind"] == "promotion":
        return json.loads(row["payload"])["active"]
    protocol = conn.execute(
        "select payload from events where job=? and kind='protocol' order by id desc limit 1",
        (row["id"],),
    ).fetchone()
    if not protocol:
        return {}
    p = json.loads(protocol[0])
    return {"job": row["id"], "program": p["candidate"], "model": p["model"]}


def latest(conn, job, kind):
    row = conn.execute(
        "select payload from events where job=? and kind=? order by id desc limit 1",
        (job, kind),
    ).fetchone()
    return json.loads(row[0]) if row else {}


def verified(conn, job, spec, plan, pair, parent):
    """Reconcile evidence counts and frozen artifacts inside the activation transaction."""
    from . import competition as lab

    try:
        if plan["protocol"] != lab.PROTOCOL or plan["budget"] != lab.BUDGET:
            return False
        if pair["baseline"] != lab.resolve(parent, spec.objective):
            return False
        lab.validate(pair["candidate"], spec.objective)
        if pair["id"] != lab.digest([pair[k]["id"] for k in ("baseline", "candidate")]):
            return False
        tr = latest(conn, job, "gate_transfer")
        n = len(lab.DECKS) * 8
        if tr["configurations"] != n or len(tr["gold_by_deck"]) != len(lab.DECKS):
            return False
        expected = {
            "screen": spec.games,
            "comparison": plan["comparison"],
            "confirmation": plan["confirmation"],
            "transfer": n * plan["transfer"],
            "recheck": tr["rechecked"] * plan["recheck"],
        }
        summary = latest(
            conn, job, "study_result" if spec.kind == "prototype" else "results"
        )
        counts = {}
        for stage, side, player, count, unique in conn.execute(
            """
            select json_extract(payload,'$.stage'),json_extract(payload,'$.side'),
            json_extract(payload,'$.player'),count(*),count(distinct json_extract(payload,'$.seed'))
            from events where job=? and kind in ('study_game','game','validation_game')
            and json_extract(payload,'$.pair')=?
            and (kind='validation_game' or json_extract(payload,'$.match')=?)
            group by 1,2,3""",
            (job, pair["id"], summary["match"]),
        ):
            if stage in expected:
                if player != pair[side]["id"] or count != unique:
                    return False
                counts[stage, side] = count
        return all(
            counts.get((stage, side)) == amount
            for stage, amount in expected.items()
            for side in ("baseline", "candidate")
        )
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return False


def finish(conn, job, spec):
    """Runs in the worker transaction that marks a job done. No model authority."""
    watch = latest(conn, job, "watch")
    if watch:
        verdict = latest(conn, job, "canary")
        if verdict.get("rollback"):
            rollback(conn, watch, verdict["reason"])
        return
    if not spec.universal or spec.kind not in ("prototype", "cycle"):
        return
    decision = latest(conn, job, "gate_decision")
    if not decision.get("eligible") or latest(conn, job, "activation"):
        return
    parent = latest(conn, job, "incumbent")
    session = conn.execute(
        "select job,mode,generation from research_session"
    ).fetchone()
    current = selected(spec.objective, conn)
    state = conn.execute(
        "select status,spec from jobs j where id=? and " + records.DEVELOPMENT, (job,)
    ).fetchone()
    pair = latest(conn, job, "pair_manifest")
    plan = latest(conn, job, "gate_plan")
    result = latest(
        conn, job, "study_result" if spec.kind == "prototype" else "results"
    )
    regression = latest(conn, job, "regression")
    eligible = (
        state
        and state["status"] == "done"
        and store.Spec.model_validate_json(state["spec"]) == spec
        and pair
        and pair["id"] == plan.get("pair") == decision.get("pair")
        and regression.get("passed") is True
        and result.get("pair") == pair["id"]
        and not (result.get("failed") or result.get("replication"))
        and result.get("match")
        and result["match"] == latest(conn, job, "gate_feasibility").get("match")
        and not conn.execute(
            "select 1 from events where kind='withdrawn' and json_extract(payload,'$.id')=?",
            (pair["candidate"]["id"],),
        ).fetchone()
        and pair["candidate"]["kind"] in ("program", "agent", "planning")
        and pair["candidate"]["objective"] == spec.objective
        and all(
            latest(conn, job, "gate_" + s).get("passed")
            and latest(conn, job, "gate_" + s).get("pair") == pair["id"]
            for s in ("feasibility", "comparison", "confirmation", "transfer")
        )
        and not latest(conn, job, "withdrawn")
    )
    if not eligible:
        reason = "unverified"
    elif current != parent:
        reason = "stale parent"
    elif not verified(conn, job, spec, plan, pair, parent):
        reason = "unverified"
    elif session["job"] != job or session["mode"] == "stopped":
        reason = "outside active session"
    elif not policy(conn) or not plan["auto"]:
        reason = "observation only"
    else:
        candidate = pair["candidate"]
        active = {
            "job": job,
            "id": candidate["id"],
            "kind": candidate["kind"],
            "program": candidate.get("program"),
            "model": candidate.get("model"),
        }
        store.record(
            conn,
            job,
            "promotion",
            {
                "active": active,
                "previous": parent,
                "pair": pair["id"],
                "objective": spec.objective,
                "delta": decision["delta"],
            },
        )
        reason = "promoted"
    store.record(conn, job, "activation", {"status": reason})


def rollback(conn, watch, reason):
    active = selected(watch["objective"], conn)
    if active and active == watch["active"]:
        store.record(
            conn,
            active["job"],
            "withdrawn",
            {"reason": reason, "automatic": True, "id": active.get("id")},
        )
        store.record(
            conn,
            active["job"],
            "rollback",
            {"reason": reason, "restored": selected(watch["objective"], conn)},
        )


def pending_watch(conn):
    """A restart between activation and the canary cannot lose the obligation."""
    for objective in ("gold", "endless"):
        from .competition import resolve

        active = selected(objective, conn)
        while active:
            try:
                resolve(active, objective)
                break
            except (
                ValueError,
                KeyError,
                IndexError,
                FileNotFoundError,
                TypeError,
            ) as exc:
                rollback(
                    conn,
                    {"objective": objective, "active": active},
                    "Invalid player or runtime change. " + type(exc).__name__,
                )
                active = selected(objective, conn)
        if (
            active.get("id")
            and not conn.execute(
                """select 1 from events w join jobs j on j.id=w.job where w.kind='watch'
            and json_extract(w.payload,'$.active.job')=? and j.status='done'""",
                (active["job"],),
            ).fetchone()
        ):
            p = latest(conn, active["job"], "promotion")
            sp = json.loads(
                conn.execute(
                    "select spec from jobs where id=?", (active["job"],)
                ).fetchone()[0]
            )
            cfg = store.Spec(
                kind="benchmark",
                objective=objective,
                deck=sp["deck"],
                stake=sp["stake"],
                games=16,
                workers=3,
                timeout=7200,
            )
            job = store.enqueue(conn, cfg)
            store.record(conn, job, "watch", p)
            conn.execute(
                "update research_session set job=?,phase='monitoring',plan=null where id=1",
                (job,),
            )
            return True
    return False


def withdraw(job):
    with store.db() as conn:
        ok = (
            latest(conn, job, "promotion")
            or conn.execute(
                """select 1 from jobs j join events e on e.job=j.id and e.kind='results'
            where j.id=? and j.status='done' and json_extract(e.payload,'$.split')='development'
            and json_extract(e.payload,'$.retain')=1 and json_extract(e.payload,'$.transfer.passed')=1""",
                (job,),
            ).fetchone()
        )
        if not ok:
            raise ValueError("No eligible universal development version")
        if not latest(conn, job, "withdrawn"):
            store.record(
                conn,
                job,
                "withdrawn",
                {
                    "reason": "operator withdrawal",
                    "id": latest(conn, job, "promotion").get("active", {}).get("id"),
                },
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("job", type=int, nargs="?")
    group.add_argument("--mode", choices=["auto", "observe"])
    args = parser.parse_args()
    if args.mode:
        store.init()
        with store.db() as conn:
            store.record(conn, None, "promotion_mode", {"enabled": args.mode == "auto"})
    else:
        withdraw(args.job)
