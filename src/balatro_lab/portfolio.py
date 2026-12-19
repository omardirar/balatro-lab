"""Evidence-aware allocation signals for the autonomous research planner."""

import json
import math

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


def snapshot(limit=80):
    """Summarize only development plans and host-measured outcomes.

    The allocation is a recommendation to Qwen, not a restriction. A separate
    ``novel`` family preserves room to challenge this taxonomy.
    """
    if type(limit) is not int or not 1 <= limit <= 240:
        raise ValueError("Invalid portfolio history limit")
    with store.read() as conn:
        rows = conn.execute(
            """select j.id,j.status,
            json_extract(d.payload,'$.family') family,
            json_extract(d.payload,'$.subtrack') subtrack,
            json_extract(d.payload,'$.stage') stage,
            json_extract(d.payload,'$.question') question,
            json_extract(d.payload,'$.hypothesis') hypothesis,
            json_extract(d.payload,'$.prior_difference') prior_difference,
            json_extract(r.payload,'$.retain') cycle_retain,
            json_extract(r.payload,'$.regression') cycle_regression,
            json_extract(r.payload,'$.metric') metric,
            json_extract(r.payload,'$.delta') delta,
            json_extract(r.payload,'$.delta_ci95') delta_ci95,
            json_extract(r.payload,'$.multiplicity.adjusted_p') adjusted_p,
            json_extract(r.payload,'$.baseline.wins') baseline_wins,
            json_extract(r.payload,'$.candidate.wins') candidate_wins,
            json_extract(r.payload,'$.candidate.n') result_n,
            json_extract(r.payload,'$.baseline.mean_ante') baseline_ante,
            json_extract(r.payload,'$.candidate.mean_ante') candidate_ante,
            json_extract(t.payload,'$.reviewable') study_reviewable,
            json_extract(t.payload,'$.failed') study_failed,
            json_extract(t.payload,'$.metric') study_metric,
            json_extract(t.payload,'$.delta') study_delta,
            json_extract(t.payload,'$.search.algorithm') algorithm,
            json_extract(t.payload,'$.search.nodes') nodes,
            json_extract(t.payload,'$.search.nodes_per_decision') nodes_per_decision,
            json_extract(t.payload,'$.search.seconds') search_seconds,
            json_extract(v.payload,'$.conclusion') conclusion,
            json_extract(v.payload,'$.next_hypothesis') next_hypothesis,
            (select count(*) from events u where u.job=j.id and u.kind='source_read') source_count,
            (select payload from events e where e.job=j.id and e.kind='failed' order by e.id desc limit 1) failure_payload
            from jobs j join events d on d.job=j.id and d.kind='direction'
            left join events r on r.job=j.id and r.kind='results'
            left join events t on t.job=j.id and t.kind='study_result'
            left join events v on v.job=j.id and v.kind in ('finding','study_review')
            where """
            + records.DEVELOPMENT
            + " order by j.id desc limit ?",
            (limit,),
        ).fetchall()

    counts = {
        family: {
            "planned": 0,
            "completed": 0,
            "failed": 0,
            "measured_positive": 0,
            "measured_regression": 0,
            "uncertain": 0,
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
        if row["status"] == "done":
            item["completed"] += 1
            if row["cycle_retain"] == 1 or row["study_reviewable"] == 1:
                item["measured_positive"] += 1
            elif row["cycle_regression"] == 1:
                item["measured_regression"] += 1
            else:
                item["uncertain"] += 1
        elif row["status"] == "failed" or row["study_failed"] == 1:
            item["failed"] += 1
        measured = {
            "metric": row["metric"] or row["study_metric"],
            "delta": row["delta"] if row["delta"] is not None else row["study_delta"],
            "delta_ci95": json.loads(row["delta_ci95"])
            if row["delta_ci95"]
            else None,
            "adjusted_p": row["adjusted_p"],
            "baseline_wins": row["baseline_wins"],
            "candidate_wins": row["candidate_wins"],
            "games": row["result_n"],
            "baseline_mean_ante": row["baseline_ante"],
            "candidate_mean_ante": row["candidate_ante"],
            "reviewable": row["study_reviewable"],
            "algorithm": row["algorithm"],
            "search_nodes": row["nodes"],
            "search_nodes_per_decision": row["nodes_per_decision"],
            "search_seconds": row["search_seconds"],
        }
        failure = (
            records.public_error(json.loads(row["failure_payload"]).get("error", ""))
            if row["failure_payload"]
            else None
        )
        recent.append(
            {
                "job": row["id"],
                "family": family,
                "subtrack": row["subtrack"],
                "stage": row["stage"],
                "question": row["question"],
                "hypothesis": row["hypothesis"],
                "prior_difference": row["prior_difference"],
                "status": row["status"],
                "measured": measured,
                "interpretation": row["conclusion"],
                "next_hypothesis": row["next_hypothesis"],
                "sources": row["source_count"],
                "failure": failure,
            }
        )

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
        item["score"] = round(mean + exploration - failure_cost, 4)
    # A soft allocation leaves all families available while favoring high-value,
    # uncertain work and preserving exploration after failed directions.
    peak = max(row["score"] for row in counts.values())
    weights = {key: math.exp((value["score"] - peak) * 2) for key, value in counts.items()}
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
            and exists(select 1 from events e where e.job=j.id and e.kind in ('results','study_result'))
            and """
            + records.DEVELOPMENT,
            (job, family),
        ).fetchone()[0]
    comparisons = tested + 1
    factor = comparisons * (comparisons + 1)
    adjusted = min(1.0, float(result["sign_p"]) * factor)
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
