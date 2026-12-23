"""Evidence-aware allocation signals for the autonomous research planner."""

import json
import math
import time

from . import records, store

FAMILIES = (
    "search",
    "rollout",
    "value_learning",
    "policy_learning",
    "evolution",
    "hybrid",
    "representation",
    "evaluation",
    "runtime",
    "transfer",
    "strategy",
    "novel",
)


def allocation(c):
    target = {"discovery": 0.5, "validation": 0.3, "diagnostics": 0.2}
    usage = {key: 0.0 for key in target}
    for row in c.execute(
        """select e.payload from events e join jobs j on j.id=e.job where
            e.kind='usage' and e.created>=? and """
        + records.DEVELOPMENT,
        (time.time() - 7 * 86400,),
    ):
        values = json.loads(row[0]).get("allocation", {})
        for key in usage:
            usage[key] += values.get(key, 0)
    total = sum(usage.values())
    shares = {key: round(n / max(1, total), 3) for key, n in usage.items()}
    # Mandatory validation is scheduled inside the host job. Spare capacity can
    # be used on new work. Never create a validation task just to hit a target.
    next_work = max(("discovery", "diagnostics"), key=lambda k: target[k] - shares[k])
    return {"week_share": shares, "target": target, "next_discretionary": next_work}


def snapshot(limit=80):
    """Summarize only development plans and host-measured outcomes.

    The allocation is a recommendation to Qwen, not a restriction. A separate
    ``novel`` family preserves room to challenge this taxonomy.
    """
    if type(limit) is not int or not 1 <= limit <= 240:
        raise ValueError("Invalid portfolio history limit")
    with store.read() as conn:
        rows = list(records.outcomes(conn, limit=limit, planned=True))
        budget = allocation(conn)

    counts = {
        family: {
            "planned": 0,
            "seconds": 0,
            "completed": 0,
            "failed": 0,
            "measured_positive": 0,
            "measured_regression": 0,
            "uncertain": 0,
            "runtime": 0,
            "score": 0.0,
            "share": 0.0,
        }
        for family in FAMILIES
    }
    recent = []
    for row in rows:
        family = row["family"] if row["family"] in counts else "novel"
        item = counts[family]
        item["planned"] += 1
        item["seconds"] += round(row.get("seconds") or 0)
        if row["status"] == "failed":
            item["failed"] += 1
        elif row["status"] == "done":
            item["completed"] += 1
            if row["effect"] == "improvement":
                item["measured_positive"] += 1
            elif row["effect"] == "regression":
                item["measured_regression"] += 1
            elif row["effect"] == "runtime":
                item["runtime"] += 1
            else:
                item["uncertain"] += 1
        recent.append(row)

    evidence_total = sum(
        item["measured_positive"] + item["measured_regression"]
        for item in counts.values()
    )
    log_total = math.log(2 + evidence_total)
    for family, item in counts.items():
        measured = item["measured_positive"] + item["measured_regression"]
        mean = (item["measured_positive"] + 0.5) / (measured + 1)
        exploration = math.sqrt(log_total / (measured + 1))
        failure_cost = 0.2 * item["failed"] / max(1, item["planned"])
        cost = min(0.25, item["seconds"] / max(1, item["planned"]) / 7200 * 0.25)
        item["score"] = round(mean + exploration - failure_cost - cost, 4)
    # A soft allocation leaves all families available while favoring high-value,
    # uncertain work and preserving exploration after failed directions.
    peak = max(row["score"] for row in counts.values())
    weights = {
        key: math.exp((value["score"] - peak) * 2) for key, value in counts.items()
    }
    total = sum(weights.values())
    for key, value in counts.items():
        value["share"] = weights[key] / total
    recommended = max(
        FAMILIES,
        key=lambda family: (
            counts[family]["score"],
            -counts[family]["planned"],
            family,
        ),
    )
    return {
        "families": counts,
        "recommended": recommended,
        "wall_time": budget,
        "history_count": len(rows),
        "recent": recent[:20],
    }


def adjust_comparison(job, result):
    """Spend a family-wise alpha budget across repeated tests in one family."""
    with store.read() as conn:
        row = conn.execute(
            "select payload from events where job=? and kind='direction' order by id desc limit 1",
            (job,),
        ).fetchone()
        if not row:
            return result
        plan = json.loads(row[0])
        family = plan.get("family", "novel")
        tested = conn.execute(
            """select count(distinct j.id) from jobs j
            join events d on d.job=j.id and d.kind='direction'
            where j.id!=? and j.status='done'
            and lower(json_extract(d.payload,'$.family'))=lower(?)
            and exists(select 1 from events e where e.job=j.id and e.kind in ('results','study_result')
              and json_extract(e.payload,'$.metric') in ('won','ante')
              and json_extract(e.payload,'$.pair') is null
              and json_extract(e.payload,'$.failed') is not 1)
            and """
            + records.DEVELOPMENT,
            (job, family),
        ).fetchone()[0]
    comparisons = tested + 1
    factor = comparisons * (comparisons + 1)
    adjusted = min(1.0, float(result.get("mean_p", result["sign_p"])) * factor)
    alpha = 0.05 / factor
    return dict(result) | {
        "raw_retain": result["retain"],
        "raw_regression": result["regression"],
        "retain": result["retain"] and adjusted < 0.05,
        "regression": result["regression"] and adjusted < 0.05,
        "multiplicity": {
            "method": "sequential family-wise alpha spending",
            "family": family,
            "comparisons": comparisons,
            "adjusted_p": adjusted,
            "alpha": alpha,
        },
    }
