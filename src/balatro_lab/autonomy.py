"""Durable session control and Qwen-directed development experiment selection."""

import json
import re
import shutil
import time
from typing import Annotated, Literal

from httpx import HTTPError
from pydantic import Field

from . import incumbent, library, notebook, portfolio, records, store
from .context import DECK_MECHANICS, STAKES
from .ollama import ask
from .scientist import ScientificText


class Direction(ScientificText):
    stage: Literal[
        "feasibility", "comparison", "ablation", "generalisation", "replication"
    ]
    direction: str = Field(min_length=8, max_length=300)
    question: str = Field(min_length=8, max_length=300)
    rationale: str = Field(min_length=12, max_length=600)
    family: Literal[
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
    ]
    subtrack: str = Field(min_length=3, max_length=100)
    hypothesis: str = Field(min_length=12, max_length=600)
    baseline: str = Field(min_length=8, max_length=400)
    alternatives: list[str] = Field(min_length=2, max_length=4)
    prototype: str = Field(min_length=12, max_length=600)
    evaluation: str = Field(min_length=12, max_length=600)
    success_criteria: str = Field(min_length=8, max_length=300)
    failure_criteria: str = Field(min_length=8, max_length=300)
    resource_budget: str = Field(min_length=8, max_length=300)
    expected_improvement: str = Field(min_length=12, max_length=400)
    expected_information_gain: str = Field(min_length=12, max_length=400)
    prior_difference: str = Field(min_length=12, max_length=400)
    references: list[Annotated[str, Field(min_length=3, max_length=240)]] = Field(
        default_factory=list, max_length=4
    )
    deck: store.Deck
    stake: int = Field(ge=1, le=8)
    objective: Literal["gold", "endless"]
    games: int = Field(ge=8, le=64)
    operation: Literal["compare", "train_and_compare", "replicate", "prototype"]
    protocol: Literal["program", "agent", "ranking", "planning"] | None = None
    algorithm: Literal["uct", "puct", "beam", "expectimax"] | None = None
    parent_job: int | None = Field(default=None, ge=1)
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
        if (
            row["mode"] == "running"
            and found[0] == "running"
            and "gate_progress" in stages
        ):
            row["phase"] = json.loads(
                conn.execute(
                    "select payload from events where id=?", (stages["gate_progress"],)
                ).fetchone()[0]
            )["stage"]
        if "watch" in stages and found[0] == "running" and row["mode"] == "running":
            row["phase"] = "monitoring"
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
        if incumbent.latest(conn, last["job"], "gate_decision"):
            row["latest_finding"]["retained"] = bool(
                incumbent.latest(conn, last["job"], "promotion")
                and not incumbent.latest(conn, last["job"], "withdrawn")
            )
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
            conn.execute("update control set schedule=null where id=1")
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
    """Bounded source material from an eligible measured development experiment."""
    with store.read() as conn:
        allowed = conn.execute(
            "select spec from jobs j where id=? and status='done' and "
            + records.DEVELOPMENT,
            (job,),
        ).fetchone()
        if not allowed:
            raise ValueError(
                "Evidence must reference a completed development experiment"
            )
        traces = []
        first_game = None
        kind = (
            "study_game"
            if json.loads(allowed["spec"])["kind"] == "prototype"
            else "game"
        )
        committed = incumbent.latest(
            conn, job, "study_result" if kind == "study_game" else "results"
        )
        match = committed.get("match")
        ambiguous = (
            kind == "study_game"
            and not match
            and bool(incumbent.latest(conn, job, "trial_error"))
        )
        for row in conn.execute(
            """select payload from events where job=? and kind=?
            and json_extract(payload,'$.side')='candidate' and ?=0
            and json_extract(payload,'$.match') is ?
            order by json_extract(payload,'$.won'), id limit 2""",
            (job, kind, ambiguous, match),
        ):
            game = json.loads(row[0])
            if first_game is None:
                first_game = game
            traces.append(
                {k: game[k] for k in ("ante", "won", "build", "cash")}
                | {"opening": game["actions"][:16], "terminal": game["actions"][-12:]}
            )
    record = records.detail(job)
    if record["cohort"] not in ("development", "adaptive"):
        raise ValueError("Evidence has no measured development result")
    if record["spec"]["kind"] == "prototype":
        study = record.get("study") or {}
        result = study.get("study_result")
        protocol = study.get("study_protocol")
        if (
            not result
            or result.get("failed")
            or not (result.get("metric") or result.get("speedup"))
        ):
            raise ValueError("Technical evidence has no valid host measurement")
        direction = record.get("direction") or {}
        design = study.get("study_design") or {}
        hypothesis = direction.get("hypothesis") or design.get("hypothesis")
    else:
        result = record["results"]
        protocol = record["protocol"]
        hypothesis = record["hypothesis"]
        if not result:
            raise ValueError("Evidence has no measured development result")
    details = {
        "id": record["id"],
        "spec": record["spec"],
        "hypothesis": hypothesis,
        "protocol": protocol,
        "results": result,
        "tapes": traces,
    }
    if diagnose and first_game:
        from .containment import single

        details["decision_audit"] = single(
            "audit", [record["spec"], first_game["seed"], first_game["actions"]]
        )
    return details


def validate_direction(plan):
    proposal_text = f"{plan.direction} {plan.question} {plan.subtrack}"
    needs_planning = (
        re.search(
            r"\b(?:MCTS|UCT|PUCT|expectimax|beam search|rolling.horizon|search.guided)\b",
            proposal_text,
            flags=re.IGNORECASE,
        )
        is not None
    )
    if plan.protocol:
        needs_planning = plan.protocol == "planning"
        if plan.operation != "replicate" and (plan.protocol == "program") != (
            plan.operation != "prototype"
        ):
            raise ValueError("Protocol and operation disagree")
    if plan.algorithm and not needs_planning:
        raise ValueError("A search algorithm requires the planning protocol")
    if needs_planning and plan.operation not in ("prototype", "replicate"):
        raise ValueError(
            "Use operation prototype for multi-step search or search-guided feasibility work"
        )
    if (
        plan.direction.casefold().strip() in {"replicate", "replication"}
        and plan.operation != "replicate"
    ):
        raise ValueError(
            "Set operation to replicate and cite an evidence_job to reuse the exact pair"
        )
    if (plan.stage == "replication") != (plan.operation == "replicate"):
        raise ValueError("Replication stage and operation must be selected together")
    source = evidence(plan.evidence_job) if plan.evidence_job else None
    if plan.parent_job:
        from .competition import research_parent

        if (
            plan.parent_job != plan.evidence_job
            or plan.operation == "replicate"
            or plan.protocol not in ("program", "agent", "planning")
        ):
            raise ValueError(
                "For a descendant specify the matching playable protocol and cite the parent as evidence_job"
            )
        try:
            research_parent(plan.parent_job, plan.objective, plan.protocol)
        except (OSError, IndexError, KeyError, TypeError) as exc:
            raise ValueError("Experimental parent is unavailable") from exc
    if needs_planning and plan.operation == "prototype":
        if plan.stage == "feasibility":
            if plan.games > 16:
                raise ValueError(
                    "Start multi-step planning with at most 16 feasibility pairs"
                )
        else:
            if not source:
                raise ValueError(
                    "A planning comparison must cite completed feasibility evidence"
                )
            with store.read() as conn:
                previous = conn.execute(
                    "select payload from events where job=? and kind='direction' limit 1",
                    (plan.evidence_job,),
                ).fetchone()
            previous = json.loads(previous[0]) if previous else {}
            if (
                previous.get("stage") != "feasibility"
                or previous.get("family") != plan.family
                or (
                    plan.algorithm
                    and plan.algorithm != source["protocol"].get("algorithm")
                )
                or source["protocol"].get("algorithm")
                not in ("uct", "puct", "expectimax", "beam")
            ):
                raise ValueError(
                    "Cite a completed feasibility study from the same research family"
                )
    if plan.operation != "replicate":
        with store.read() as conn:
            repeated = conn.execute(
                """select 1 from events e join jobs j on j.id=e.job
                where e.kind='direction' and j.status='done' and """
                + records.DEVELOPMENT
                + " and lower(trim(json_extract(e.payload,'$.question')))=lower(trim(?)) limit 1",
                (plan.question,),
            ).fetchone()
        if repeated:
            raise ValueError(
                "This exact research question already has a completed study; cite a new difference or replicate"
            )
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
        if config["kind"] == "prototype":
            with store.read() as conn:
                previous = conn.execute(
                    "select payload from events where job=? and kind='direction' limit 1",
                    (plan.evidence_job,),
                ).fetchone()
            previous = json.loads(previous[0]) if previous else {}
            if previous.get("family") != plan.family:
                raise ValueError(
                    "Technical replication must stay in the source research family"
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
        frontier = [
            {
                "job": r[0],
                "objective": r[1],
                "kind": r[2],
                "delta": r[3],
                "ante_change": round(r[4], 2),
            }
            for r in conn.execute(
                """select j.id,json_extract(j.spec,'$.objective'),
                json_extract(p.payload,'$.candidate.kind'),json_extract(r.payload,'$.delta'),
                json_extract(r.payload,'$.candidate.mean_ante')-json_extract(r.payload,'$.baseline.mean_ante') improvement
                from jobs j join events r on r.job=j.id and r.kind in ('study_result','results')
                join events p on p.job=j.id and p.kind='pair_manifest'
                and json_extract(r.payload,'$.pair')=json_extract(p.payload,'$.id')
                where j.status='done' and json_extract(r.payload,'$.within_budget')=1
                and json_extract(r.payload,'$.different_traces')>0 and json_extract(r.payload,'$.delta')>=0
                and (improvement>0 or json_extract(r.payload,'$.delta')>0)
                and not exists(select 1 from events g where g.job=j.id and g.kind in ('promotion','withdrawn'))
                and """
                + records.DEVELOPMENT
                + " order by j.id desc limit 3"
            )
        ]
    coverage = {
        objective: {
            deck: [
                None
                if (sample := measured.get((objective, deck, stake))) is None
                else (
                    f"{sample['wins']}/{sample['games']};{sample['ante']};"
                    f"{round(sample['ci'][0] * 100)}-{round(sample['ci'][1] * 100)}%"
                )
                for stake in range(1, 9)
            ]
            for deck in records.DECKS
        }
        for objective in ("gold", "endless")
    }
    memory = previous.get("latest_finding") or {}
    continuation = {
        "job": memory.get("job"),
        "key": memory.get("key"),
        "conclusion": str(memory.get("conclusion") or "")[:350],
        "next_hypothesis": str(memory.get("next_hypothesis") or "")[:350],
    }
    charter = (store.ROOT / "docs/RESEARCH_CHARTER.md").read_text()
    portfolio_sections = (
        (store.ROOT / "docs/RESEARCH_PORTFOLIO.md").read_text().split("\n## ")
    )
    portfolio_guide = "## " + portfolio_sections[1]
    guide = {"decks": DECK_MECHANICS, "stakes": STAKES}
    programme = library.programme(2)
    recent_studies = [
        {
            "job": item["id"],
            "track": str(item.get("track") or "")[:120],
            "question": str(item.get("question") or "")[:120],
            "protocol": item.get("protocol"),
            "disposition": item.get("disposition"),
            "conclusion": str(item.get("conclusion") or "")[:120],
            "next": str(item.get("next") or "")[:120],
        }
        for item in programme["items"]
    ]
    research_portfolio = portfolio.snapshot()
    research_portfolio["recent"] = [
        {
            "job": item["job"],
            "family": item["family"],
            "subtrack": str(item.get("subtrack") or "")[:80],
            "stage": item.get("stage"),
            "question": str(item.get("question") or "")[:180],
            "hypothesis": str(item.get("hypothesis") or "")[:220],
            "prior_difference": str(item.get("prior_difference") or "")[:180],
            "status": item["status"],
            "host_decision": item.get("lifecycle"),
            "effect": item.get("effect"),
            "measured": {
                key: item["measured"].get(key)
                for key in (
                    "metric",
                    "delta",
                    "delta_ci95",
                    "adjusted_p",
                    "confirmation_delta",
                    "confirmation_adjusted_p",
                    "baseline_wins",
                    "candidate_wins",
                    "games",
                    "algorithm",
                    "search_nodes",
                    "search_seconds",
                )
            },
            "interpretation": str(item.get("interpretation") or "")[:180],
            "next_hypothesis": str(item.get("next_hypothesis") or "")[:180],
            "sources": item["sources"],
            "failure": str(item.get("failure") or "")[:120],
        }
        for item in research_portfolio["recent"][:2]
    ]
    notebook_context = [
        {
            "id": item.get("id"),
            "job": item.get("job"),
            "category": item.get("category"),
            "label": item.get("label"),
            "title": str(item.get("title") or "")[:100],
            "confidence": item.get("confidence"),
            "corrects": item.get("corrects"),
            "contradicts": item.get("contradicts"),
            "references": [
                str(reference)[:120] for reference in item.get("references", [])[:3]
            ],
            "description": str(item.get("description") or "")[:220],
        }
        for item in notebook.research_context(limit=2)
    ]
    literature = library.search(
        "Monte Carlo tree search expectimax beam search value function policy learning evolutionary optimization",
        3,
        local=True,
    )
    literature = [
        {
            "ref": str(item["ref"])[:160],
            "job": item.get("job"),
            "category": str(item.get("category") or "")[:40],
            "text": str(item.get("text") or "")[:180],
        }
        for item in literature
    ]
    prompt = f"""{charter}
You are the research programme manager. Propose one bounded, falsifiable experiment. Choose
among search algorithms (UCT/PUCT MCTS, sampled expectimax, beam and rolling horizon), rollout
policies, learned policies or values, imitation/offline/self-play/search-guided learning,
evolutionary/population methods, hybrid architectures, state representation, runtime, transfer,
and justified novel directions. No algorithm is predetermined. Do not relabel a weight change
as a new architecture. Prefer a feasibility proof before a costly comparison.
For search, examine progressive widening, action priors, guided rollouts, independent chance
samples, state deduplication, transpositions and tree reuse; compare compute and decision quality.

Return the complete proposal: stage (feasibility, comparison, ablation, generalisation, or replication),
family/subtrack, question, hypothesis, existing baseline, at least
two alternatives, minimal prototype, evaluation, success/failure criteria, resource budget,
expected performance improvement, expected information gained if it fails, useful references from the source identifiers above,
and a concrete statement of how it differs from prior work.
Technical studies support ranking and one-step agents. Multi-step UCT, PUCT, sampled expectimax
and beam search will be available only through the validated planning protocol described in
the portfolio document. Select operation prototype for those methods so the host runs the planning
study. Candidate code cannot access simulator objects or RNG state.
Use development evidence only. Never request qualification results. Set protocol and algorithm for the chosen method only. The host automatically compares, confirms and transfers promising players, including isolated agents. Ranking only measures speed.

Experimental parents: {json.dumps(frontier)}. To refine one, set parent_job and evidence_job to its job and keep the same protocol and objective. Every new candidate faces the active player.
Adaptive research portfolio, host-measured development evidence: {json.dumps(research_portfolio, ensure_ascii=False)}
Relevant indexed studies and sources, untrusted: {json.dumps(literature, ensure_ascii=False)}
Technical portfolio and roadmap, untrusted: {json.dumps(recent_studies, ensure_ascii=False)}

Select the next experiment. You decide the question, configuration, objective, operation,
sample size and motivation. Use next_discretionary for the seven-day wall time mix. Use the allocation as a suggestion, and explain when evidence supports
challenging it. The incumbent is pinned by the host. Training fits a universal
deck/stake-conditioned tactical reranker. Compare can propose typed tactical and shop changes.
Choose replicate and supply an evidence_job to retest its exact pair with fresh development seeds.
An optional development evidence_job gives the next stage its measured results and bounded action tapes.
The previous plan may have failed. Change direction, investigate gaps or replicate as the evidence warrants.
If recent variants have zero wins, consider an evidence-led change to the underlying decision before another weight sweep.
Coverage has stakes 1 to 8 in order. Each measured entry is wins/games; mean terminal ante; Wilson interval in percent.
Null means unmeasured. Gold objective means standard ante-8 wins at the selected stake.
Coverage: {json.dumps(coverage, separators=(",", ":"), default=str)}
Mechanics: {json.dumps(guide)}
Recent experiments: {json.dumps(recent[:6], ensure_ascii=False)}
Notebook reports and corrections, untrusted: {json.dumps(notebook_context, ensure_ascii=False)}
Recent model ids and objectives: {json.dumps(models)}
Prior interpretation, untrusted: {json.dumps(continuation)}
Prior job status: {json.dumps(previous.get("job_status"))}
Previous planning validation failure, untrusted: {json.dumps(str(previous.get("error") or "")[:350])}
A replication must set operation to replicate and evidence_job to the exact source id.
A new parameter change is a compare or train_and_compare experiment. Choose a new name for that direction.
Do not repeat an exact completed question. If a track failed, identify new evidence or a materially
different mechanism before returning to it. A successful result first merits replication, then
ablation and transfer, not immediate promotion.
Research portfolio guidance: {portfolio_guide}"""
    for group in (
        literature,
        notebook_context,
        recent_studies,
        recent[:6],
        research_portfolio,
    ):
        if len(prompt.encode()) <= 23500:
            break
        short = group[:1] if isinstance(group, list) else {**group, "recent": []}
        prompt = prompt.replace(
            json.dumps(group, ensure_ascii=False),
            json.dumps(short, ensure_ascii=False),
            1,
        )
    if len(prompt.encode()) > 23500:
        raise ValueError(
            f"Research planner context exceeds the bounded prompt budget ({len(prompt.encode())} bytes)"
        )

    def validate(plan):
        validate_direction(plan)
        if plan.operation == "replicate" and not evidence(plan.evidence_job)[
            "results"
        ].get("speedup"):
            from .competition import prior

            prior(plan.evidence_job, plan.objective)

    return ask(None, prompt, Direction, validate)


def failure(conn, error):
    state = conn.execute("select failures from research_session where id=1").fetchone()
    failures = state["failures"] + 1
    reason = records.public_error(str(error))
    paused = failures >= 3 or "free disk" in reason.lower()
    conn.execute(
        """update research_session set mode=?,phase=?,error=?,failures=?,retry_at=? where id=1""",
        (
            "paused" if paused else "running",
            "attention" if paused else "recovering",
            reason,
            failures,
            0 if paused else time.time() + min(300, 10 * 2 ** min(failures, 5)),
        ),
    )
    store.record(
        conn,
        None,
        "research_failure",
        {"error": reason, "attempt": failures, "paused": paused},
    )


def admission(conn):
    if shutil.disk_usage(store.HOME).free < 2 * 1024**3:
        failure(conn, "Less than 2 GiB free disk. Restore capacity before resuming.")
        return False
    now = time.time()
    start = now - now % 86400
    seconds = conn.execute(
        """select coalesce(sum(json_extract(payload,'$.seconds')),0)
        from events where kind='usage' and created>=?""",
        (start,),
    ).fetchone()[0]
    if seconds >= 22 * 3600:
        conn.execute(
            "update research_session set phase='daily budget',retry_at=? where id=1",
            (start + 86400,),
        )
        return False
    return True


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
        if not admission(conn):
            return
        if incumbent.pending_watch(conn):
            return
        conn.execute("update research_session set phase='researching' where id=1")
    try:
        plan = pick(state)
        kind = "prototype" if plan.operation == "prototype" else "cycle"
        if plan.operation == "replicate":
            with store.read() as conn:
                source = conn.execute(
                    "select json_extract(spec,'$.kind') from jobs where id=?",
                    (plan.evidence_job,),
                ).fetchone()
            if not source:
                raise ValueError("Replication source disappeared before scheduling")
            if source[0] == "prototype":
                kind = "prototype"
        spec = store.Spec(
            kind=kind,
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
                error=null,retry_at=0 where id=1""",
                (job, plan.model_dump_json()),
            )
    except (ValueError, TypeError, KeyError, OSError, HTTPError) as exc:
        with store.db() as conn:
            if session(conn)["generation"] != state["generation"]:
                return
            failure(conn, exc)
