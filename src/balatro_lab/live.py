"""Compact development-only snapshots and resumable activity from one SQLite read."""

import asyncio
import json
import time

from . import autonomy, records, store


def snapshot(conn):
    state = autonomy.session(conn)
    state.pop("finding", None)
    latest = state.pop("latest_finding", None)
    if latest:
        state["latest_finding"] = {
            k: latest.get(k)
            for k in (
                "job",
                "key",
                "hypothesis",
                "conclusion",
                "next_hypothesis",
                "verdict",
                "retained",
                "model",
            )
        }
        result = latest.get("results") or {}
        state["latest_finding"]["comparison"] = {
            k: result.get(k)
            for k in (
                "better",
                "worse",
                "delta",
                "sign_p",
                "regression",
                "metric",
                "different_traces",
            )
        }
        for side in ("candidate", "baseline"):
            state["latest_finding"][side] = {
                k: result.get(side, {}).get(k)
                for k in ("wins", "n", "ci95", "mean_ante", "win_rate", "mean_score")
            }
    state["job_error"] = None
    if state.get("job_status") == "failed":
        failed = conn.execute(
            "select payload from events where job=? and kind='failed' order by id desc limit 1",
            (state["job"],),
        ).fetchone()
        if failed:
            state["job_error"] = records.public_error(json.loads(failed[0])["error"])
    state["experiment"] = None
    if state.get("job_status") in ("queued", "running"):
        job = state["job"]
        row = conn.execute(
            """select kind,created,json_extract(payload,'$.progress') progress
            from events where job=? order by id desc limit 1""",
            (job,),
        ).fetchone()
        state["experiment"] = dict(row) | {"job": job}
        progress = conn.execute(
            """select created,json_extract(payload,'$.pairs_completed') completed,
            json_extract(payload,'$.pairs_planned') planned,json_extract(payload,'$.stage') stage,
            json_extract(payload,'$.progress') progress from events where job=? and kind in
            ('validation_game','study_game','game','reference_game','selfplay','checkpoint')
            order by id desc limit 1""",
            (job,),
        ).fetchone()
        if progress:
            state["experiment"].update(
                at=progress["created"],
                pairs=progress["completed"],
                total=progress["planned"],
                measured_stage=progress["stage"],
                progress=progress["progress"],
            )
    heartbeat = conn.execute("select heartbeat from control").fetchone()[0]
    state["worker"] = time.time() - heartbeat < 12
    if not state["worker"] and state["mode"] == "running":
        state["phase"] = "recovering"
    for field, kind in (
        ("last_decision", "direction"),
        ("last_success", "done"),
        ("last_failure", "failed"),
    ):
        row = conn.execute(
            """select e.job,e.created from events e join jobs j on e.job=j.id
            where e.kind=? and not exists(select 1 from events f where f.job=j.id and
            ((f.kind='study_result' and json_extract(f.payload,'$.failed')=1) or
            (f.kind='canary' and json_extract(f.payload,'$.rollback')=1)) and e.kind='done') and """
            + records.DEVELOPMENT
            + " order by e.id desc limit 1",
            (kind,),
        ).fetchone()
        state[field] = dict(row) if row else None
    row = conn.execute(
        """select t.job,t.created from events t join jobs j on j.id=t.job
        where ((t.kind='study_result' and json_extract(t.payload,'$.failed')=1)
             or t.kind='rollback') and """
        + records.DEVELOPMENT
        + " order by t.id desc limit 1"
    ).fetchone()
    if row and (
        not state["last_failure"] or row["created"] > state["last_failure"]["created"]
    ):
        state["last_failure"] = dict(row)
    return state


def frame(after=None):
    with store.read() as conn:
        top = conn.execute("select coalesce(max(id),0) from events").fetchone()[0]
        initial = after is None or after > top
        kinds = records.ACTIVITY_KINDS
        query = (
            """select e.id,e.job,e.created,e.kind,
            case when e.kind='research_control' then json_extract(e.payload,'$.action')
            when e.kind='direction' then json_extract(e.payload,'$.question')
            when e.kind='proposal' then json_extract(e.payload,'$.hypothesis')
            when e.kind in ('failed','retry','research_failure') then json_extract(e.payload,'$.error')
            end description from events e left join jobs j on j.id=e.job
            where e.id>? and e.kind in ("""
            + ",".join("?" for _ in kinds)
            + """
            ) and (e.job is null or ("""
            + records.DEVELOPMENT
            + ")) order by e.id "
        )
        rows = conn.execute(
            query + ("desc limit 16" if initial else "asc limit 64"),
            (0 if initial else after, *kinds),
        ).fetchall()
        events = [dict(r) for r in rows]
        if initial:
            events.reverse()
        for item in events:
            if item["kind"] in ("failed", "retry", "research_failure"):
                item["description"] = records.public_error(item["description"] or "")
        cursor = events[-1]["id"] if len(events) == 64 else top
        return {"cursor": cursor, "state": snapshot(conn), "activity": events}


async def stream(after):
    previous = None
    sent = 0
    while True:
        data = await asyncio.to_thread(frame, after)
        now = time.monotonic()
        if previous != data["state"] or data["activity"] or now - sent >= 12:
            yield f"id: {data['cursor']}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"
            sent = now
            previous = data["state"]
        after = data["cursor"]
        await asyncio.sleep(0.05 if len(data["activity"]) == 64 else 2)
