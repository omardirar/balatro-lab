"""Frozen players and verified paired matches. Only the host can advance a player."""

import base64
import hashlib
import json
import math
import statistics
import sys
import time
from importlib.metadata import version
from itertools import batched

from . import evaluate, incumbent, store
from .context import DECKS
from .search import Program

PROTOCOL = "competition-v2"
BUDGET = {
    "max_steps": 1800,
    "max_seconds_per_game": 180,
    "max_ratio": 10,
    "prototype_cpu_s": 30,
    "prototype_memory_mib": 1024,
    "scenario_version": 2,
}
FIELDS = (
    "algorithm",
    "worlds",
    "search_depth",
    "simulations",
    "beam_width",
    "branching",
    "node_budget",
    "game_node_budget",
    "rollout_steps",
    "widening",
    "exploration",
)


def digest(value):
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, allow_nan=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


def runtime():
    modules = (
        "arena",
        "search",
        "context",
        "formula",
        "planning",
        "prototypes",
        "prototype_runtime",
        "compute",
        "containment",
        "train",
        "evaluate",
        "competition",
    )
    return digest(
        {
            "python": list(sys.version_info[:3]),
            "engine": version("jackdaw"),
            "torch": version("torch"),
            "protocol": PROTOCOL,
            "limits": BUDGET,
            "files": {
                f: hashlib.sha256(
                    (store.ROOT / "src/balatro_lab" / (f + ".py")).read_bytes()
                ).hexdigest()
                for f in modules
            },
        }
    )


def identify(obj):
    # A model's locator can change without changing its weights.
    return digest({k: v for k, v in obj.items() if k not in ("id", "model")})


def builtin(objective, program=None, model=None):
    checkpoint = None
    if model:
        from .train import model_input

        checkpoint = hashlib.sha256(
            base64.b64decode(model_input(model), validate=True)
        ).hexdigest()
    data = {
        "kind": "program",
        "objective": objective,
        "program": (program or Program()).model_dump(),
        "model": model,
        "weights": checkpoint,
        "runtime": runtime(),
    }
    return data | {"id": identify(data)}


def isolated(objective, implementation, fit=None, planning=None):
    from .sources import PINS

    code = implementation["source"]
    lang = implementation.get("language", "python")
    wheel = implementation.get("wheel")
    if (
        lang not in ("lua", "python")
        or len(code) > 4800
        or (lang == "lua" and (planning or wheel or fit is not None))
    ):
        raise ValueError("Unsupported isolated player")
    if wheel and hashlib.sha256(
        base64.b64decode(wheel, validate=True)
    ).hexdigest() not in {p[1] for p in PINS.values()}:
        raise ValueError("Unreviewed dependency")
    data = {
        "kind": "planning" if planning else "agent",
        "objective": objective,
        "implementation": {"source": code, "language": lang, "wheel": wheel},
        "fit": fit,
        "planning": {k: planning[k] for k in FIELDS} if planning else None,
        "runtime": runtime(),
    }
    return data | {"id": identify(data)}


def validate(player, objective):
    if player["objective"] != objective or player.get("id") != identify(player):
        raise ValueError("Player identity mismatch")
    if player["kind"] == "program":
        expected = builtin(
            objective, Program.model_validate(player["program"]), player["model"]
        )
    else:
        expected = isolated(
            objective, player["implementation"], player["fit"], player["planning"]
        )
    if player != expected:
        raise ValueError(
            "Player runtime or artifacts changed. Requalification required."
        )


def pinned(job, objective):
    events = store.events(job, "incumbent", 1)
    if events:
        return events[0]["payload"]
    parent = incumbent.selected(objective)
    with store.db() as conn:
        store.record(conn, job, "incumbent", parent)
    return parent


def prior(job, objective):
    with store.read() as conn:
        pair = incumbent.latest(conn, job, "pair_manifest")
        row = conn.execute("select spec,status from jobs where id=?", (job,)).fetchone()
        measured = incumbent.latest(
            conn,
            job,
            "study_result"
            if row and json.loads(row["spec"])["kind"] == "prototype"
            else "results",
        )
    if (
        not pair
        or not row
        or measured.get("pair") != pair["id"]
        or measured.get("failed")
        or row["status"] != "done"
        or json.loads(row["spec"])["kind"] == "final"
    ):
        raise ValueError("Missing frozen development pair")
    for side in ("baseline", "candidate"):
        validate(pair[side], objective)
    if pair["id"] != digest([pair[s]["id"] for s in ("baseline", "candidate")]):
        raise ValueError("Invalid frozen pair")
    return pair


def research_parent(job, objective, kind):
    """A challenger may inform a descendant but never replaces the comparison baseline."""
    from . import records

    with store.read() as c:
        row = c.execute(
            "select 1 from jobs j where j.id=? and " + records.DEVELOPMENT, (job,)
        ).fetchone()
        if not row or incumbent.latest(c, job, "withdrawn"):
            raise ValueError("Ineligible experimental parent")
    player = prior(job, objective)["candidate"]
    if player["kind"] != kind:
        raise ValueError("Incompatible experimental parent")
    return player


def resolve(parent, objective):
    if parent.get("id"):
        player = prior(parent["job"], objective)["candidate"]
        if player["id"] != parent["id"]:
            raise ValueError("Stale player reference")
        return player
    return builtin(
        objective,
        Program.model_validate(parent["program"]) if parent else None,
        parent.get("model"),
    )


def block(job, stage, deck, stake, n):
    """Allocate non-overlapping eight-character development seed ranges.

    Permuting the base-36 space avoids adjacent seed strings. Each job has 32
    stages, each stage has 120 cells and each cell can use up to 128 draws.
    """
    stages = (
        "screen",
        "comparison",
        "confirmation",
        "transfer",
        "recheck",
        "canary",
        "diagnostic",
        "replication",
    ) + tuple("without_" + key for key in (*Program.model_fields, "model"))
    if not 1 <= n <= 128 or not 1 <= stake <= 8 or job < 1 or len(stages) > 32:
        raise ValueError("Invalid development block")
    offset = (
        (((job - 1) * 32 + stages.index(stage)) * len(DECKS) + DECKS.index(deck)) * 8
        + stake
        - 1
    )
    size = 36**7
    if offset * 128 + n > size:
        raise ValueError("Development seed space exhausted")

    def encode(i):
        x = ((offset * 128 + i) * 2654435761 + 1580030173) % size
        raw = ""
        for _ in range(7):
            x, digit = divmod(x, 36)
            raw = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"[digit] + raw
        return "X" + raw

    return [encode(i) for i in range(n)]


def metrics():
    return dict.fromkeys(
        (
            "nodes",
            "decisions",
            "simulations",
            "seconds",
            "leaf_evaluations",
            "value_cache_hits",
            "fallbacks",
        ),
        0,
    )


def play_side(spec, player, items, scenarios):
    """Yield only independently verified rows. Candidate code never enters this interpreter."""
    if player["kind"] == "program":
        program = Program.model_validate(player["program"])
        for chunk in batched(items, 16):
            args = [
                (
                    sp.model_copy(update={"scenario": scenarios[seed]}),
                    seed,
                    program,
                    player["model"],
                    False,
                )
                for sp, seed in chunk
            ]
            start = time.monotonic()
            rows = list(evaluate.batch(spec, args))
            elapsed = (
                (time.monotonic() - start) * min(len(chunk), spec.workers) / len(chunk)
            )
            for row, _ in rows:
                yield row, elapsed, None
    else:
        from .prototypes import play_isolated

        for sp, seed in items:
            yield play_isolated(sp, seed, player, scenarios[seed])


def games(job, spec, pair, stage, cells, attempt, kind):
    """The identity includes stage, candidate, simulator, parent, attempt and configuration."""
    expected = [
        (spec.model_copy(update={"deck": deck, "stake": stake}), seed)
        for deck, stake, seeds in cells
        for seed in seeds
    ]
    scenarios = {
        seed: digest(
            [
                PROTOCOL,
                0 if stage == "fixed_reference" else job,
                stage,
                sp.deck,
                sp.stake,
                i,
            ]
        )[:16]
        for i, (sp, seed) in enumerate(expected)
    }
    if len(scenarios) != len(expected):
        raise ValueError("Seed collision across comparison cells")
    match = digest(
        [
            job,
            pair["id"],
            stage,
            attempt,
            [(sp.deck, sp.stake, s) for sp, s in expected],
        ]
    )
    with store.read() as conn:
        cache = {
            (r["side"], r["seed"]): r
            for row in conn.execute(
                "select payload from events where job=? and kind=? and json_extract(payload,'$.match')=?",
                (job, kind, match),
            )
            for r in (json.loads(row[0]),)
        }
    result = []
    for side in ("baseline", "candidate"):
        player = pair[side]
        todo = [(sp, s) for sp, s in expected if (side, s) not in cache]
        complete = sum(1 for side_key, _ in cache if side_key == "candidate")
        for (sp, seed), (row, elapsed, search) in zip(
            todo, play_side(spec, player, todo, scenarios), strict=True
        ):
            if (
                row["seed"] != seed
                or row["deck"] != sp.deck
                or row["stake"] != sp.stake
            ):
                raise ValueError("Unexpected match identity")
            meta = {
                "match": match,
                "pair": pair["id"],
                "attempt": attempt,
                "player": player["id"],
                "stage": stage,
                "side": side,
                "scenario": scenarios[seed],
            }
            complete += int(side == "candidate")
            entry = (
                row
                | meta
                | {
                    "pairs_completed": complete,
                    "pairs_planned": len(expected),
                    "elapsed": elapsed,
                    "search": search,
                    "progress": (len(cache) + 1) / (2 * len(expected)),
                }
            )
            with store.db() as conn:
                store.record(conn, job, kind, entry)
                if search is not None:
                    store.record(
                        conn,
                        job,
                        "study_search",
                        meta
                        | search
                        | {"seed": seed, "algorithm": player["planning"]["algorithm"]},
                    )
            cache[side, seed] = entry
        result.append([cache[side, s] for _, s in expected])
    return result


def measure(rows, objective, pair):
    base, trial = rows
    result = evaluate.compare(base, trial, objective)
    times = [[r["elapsed"] for r in arm] for arm in rows]
    result.update(
        different_traces=sum(
            a["actions"] != b["actions"] for a, b in zip(base, trial, strict=True)
        ),
        seconds=times[0] + times[1],
        tests=len(trial) * 2,
        match=trial[0]["match"],
        pair=pair["id"],
        timing={
            "baseline": statistics.mean(times[0]),
            "candidate": statistics.mean(times[1]),
        },
    )
    changes = []
    for a, b in zip(base, trial, strict=True):
        divergence = next(
            (
                i
                for i, (x, y) in enumerate(
                    zip(a["actions"], b["actions"], strict=False)
                )
                if x != y
            ),
            None,
        )
        if divergence is not None:
            changes.append(
                {
                    "step": divergence,
                    "from": a["actions"][divergence][0],
                    "to": b["actions"][divergence][0],
                }
            )
    result["diagnostics"] = {
        "first_change": changes[0] if changes else None,
        "round_delta": statistics.mean(
            b.get("round", 0) - a.get("round", 0)
            for a, b in zip(base, trial, strict=True)
        ),
        "actions_per_second": [
            sum(r["steps"] for r in arm) / max(0.001, sum(t))
            for arm, t in zip(rows, times, strict=True)
        ],
        "last_cash": [
            statistics.mean([r["cash"][-1] for r in arm if r.get("cash")] or [0])
            for arm in rows
        ],
    }
    result["within_budget"] = (
        max(result["seconds"]) <= BUDGET["max_seconds_per_game"]
        and result["timing"]["candidate"]
        <= max(1, result["timing"]["baseline"]) * BUDGET["max_ratio"]
    )
    if pair["candidate"]["kind"] == "planning":
        totals = {k: sum(r["search"][k] for r in trial) for k in metrics()}
        result["search"] = totals | {
            "algorithm": pair["candidate"]["planning"]["algorithm"],
            "leaf_evaluations_per_decision": totals["leaf_evaluations"]
            / max(1, totals["decisions"]),
            "nodes_per_decision": totals["nodes"] / max(1, totals["decisions"]),
            "decisions_per_second": totals["decisions"] / max(1e-9, totals["seconds"]),
            "baseline_seconds": times[0],
            "candidate_seconds": times[1],
        }
    return result


def contest(job, spec, base, trial, *, attempt=0, seedset=None, replication=None):
    pair = {
        "id": digest([base["id"], trial["id"]]),
        "baseline": base,
        "candidate": trial,
    }
    with store.db() as conn:
        previous = incumbent.latest(conn, job, "pair_manifest")
        if previous != pair:
            store.record(conn, job, "pair_manifest", pair)
    if replication:
        original = prior(replication, spec.objective)
        if original != pair:
            raise ValueError("Replication requires the exact original pair")
    stage = "replication" if replication else "screen"
    seeds = seedset or block(job, stage, spec.deck, spec.stake, spec.games)
    if len(seeds) != spec.games or len(set(seeds)) != spec.games:
        raise ValueError("Invalid match seed set")
    kind = "study_game" if spec.kind == "prototype" else "game"
    rows = games(
        job, spec, pair, stage, [(spec.deck, spec.stake, seeds)], attempt, kind
    )
    result = measure(rows, spec.objective, pair)
    result["local_retain"] = result["retain"]
    result["retain"] = False
    return result


def register(job, spec, pair):
    """Precommit the decision rule before seeing a confirmation result."""
    with store.db() as conn:
        saved = incumbent.latest(conn, job, "gate_plan")
        if saved:
            if saved["pair"] != pair["id"]:
                raise ValueError("Candidate changed during validation")
            return saved
        fp = digest([pair["id"], spec.deck, spec.stake, spec.objective, PROTOCOL])
        repeats = conn.execute(
            """select count(*) from events e join jobs j on j.id=e.job where
            kind='gate_plan' and json_extract(payload,'$.fingerprint')=? and j.status='done'
            and (?=0 or json_extract(payload,'$.auto')=1)""",
            (fp, incumbent.policy(conn)),
        ).fetchone()[0]
        plan = {
            "pair": pair["id"],
            "fingerprint": fp,
            "duplicate": bool(repeats),
            "auto": incumbent.policy(conn),
            "comparison": max(32, spec.games),
            "confirmation": 128,
            "transfer": 4,
            "recheck": 16,
            "minimum": 0.02 if spec.objective == "gold" else 0.25,
            "margin": 0.10 if spec.objective == "gold" else 0.5,
            "budget": BUDGET,
            "objective": spec.objective,
            "protocol": PROTOCOL,
        }
        store.record(conn, job, "gate_plan", plan)
        return plan


def stage_result(job, stage, pair, fn):
    prev = store.events(job, "gate_" + stage, 1)
    if prev:
        result = prev[0]["payload"]
        if result["pair"] != pair["id"]:
            raise ValueError("Stale gate evidence")
        return result
    store.log(job, "gate_progress", stage=stage, pair=pair["id"])
    result = fn() | {"pair": pair["id"]}
    store.record_once(job, "gate_" + stage, **result)
    return result


def paired(job, spec, pair, stage, n):
    seeds = block(job, stage, spec.deck, spec.stake, n)
    rows = games(
        job, spec, pair, stage, [(spec.deck, spec.stake, seeds)], 0, "validation_game"
    )
    return measure(rows, spec.objective, pair)


def forecast(pilot, plan, allocation):
    """Fixed sample, empirical discordance. This estimate cannot authorise a promotion."""
    n = plan["confirmation"]
    pairs = pilot["candidate"]["n"]
    out = {
        "pairs": n,
        "alpha": allocation["alpha"],
        "arm_seconds": n * sum(pilot["timing"].values()),
        "pilot_pairs": pairs,
    }
    if pilot["metric"] != "won":
        return out
    discord = pilot["better"] + pilot["worse"]
    q = discord / pairs
    p = pilot["better"] / max(1, discord)

    def pmf(n, k, rate):
        return math.comb(n, k) * rate**k * (1 - rate) ** (n - k)

    # Integrate over pilot-based numbers of discordances and favourable pairs.
    chance = 0.0
    for m in range(1, n + 1):
        weight = pmf(n, m, q)
        tail = 0.0
        for k in range(m, m // 2, -1):
            tail += pmf(m, k, 0.5)
            if 2 * tail >= allocation["alpha"] or (2 * k - m) / n < plan["minimum"]:
                break
            chance += weight * pmf(m, k, p)
    return out | {"discordance": q, "estimated_pass": min(1.0, chance)}


def confirm(job, spec, pair, plan):
    with store.db() as conn:
        allocation = incumbent.latest(conn, job, "confirmation_budget")
        if not allocation:
            k = (
                1
                + conn.execute(
                    "select count(*) from events where kind='confirmation_budget'"
                ).fetchone()[0]
            )
            allocation = {"ordinal": k, "alpha": 0.05 / (k * (k + 1))}
            store.record(conn, job, "confirmation_budget", allocation)
    pilot = store.events(job, "gate_comparison", 1)[0]["payload"]
    store.record_once(job, "confirmation_forecast", **forecast(pilot, plan, allocation))
    r = paired(job, spec, pair, "confirmation", plan["confirmation"])
    p = r.get("mean_p", r["sign_p"])
    adjusted = min(1, p * allocation["ordinal"] * (allocation["ordinal"] + 1))
    return (
        r
        | allocation
        | {
            "adjusted_p": adjusted,
            "passed": bool(
                r["within_budget"]
                and r["delta"] >= plan["minimum"]
                and adjusted < 0.05
                and r["different_traces"]
            ),
        }
    )


def transfer(job, spec, pair, plan):
    cells = [(deck, stake) for deck in DECKS for stake in range(1, 9)]

    def run(stage, keys, n):
        configs = [(d, s, block(job, stage, d, s, n)) for d, s in keys]
        sides = games(job, spec, pair, stage, configs, 0, "validation_game")
        return {
            key: [arm[i * n : (i + 1) * n] for arm in sides]
            for i, key in enumerate(keys)
        }

    samples = run("transfer", cells, plan["transfer"])

    def at_risk(r):
        return r["delta"] < 0 or (
            r["worse"] and r["delta_ci95"] and r["delta_ci95"][0] < -plan["margin"]
        )

    flagged = [
        k
        for k, v in samples.items()
        if k[1] == 8 or at_risk(evaluate.compare(*v, spec.objective))
    ]
    extra = run("recheck", flagged, plan["recheck"])
    deltas = []
    gold = []
    adverse = []
    unresolved = []
    gold_by_deck = {}
    within = True
    for key, arms in samples.items():
        if key in extra:
            arms = [a + b for a, b in zip(arms, extra[key], strict=True)]
        r = measure(arms, spec.objective, pair)
        within &= r["within_budget"]
        deltas.append(r["delta"])
        if key[1] == 8:
            gold.append(r["delta"])
            gold_by_deck[key[0]] = {
                "delta": r["delta"],
                "ci95": r["delta_ci95"],
                "pairs": len(arms[0]),
            }
        if r["delta"] < -plan["margin"]:
            adverse.append([*key, r["delta"]])
        elif r["worse"] and r["delta_ci95"] and r["delta_ci95"][0] < -plan["margin"]:
            unresolved.append([*key, r["delta"]])
        store.record_once(
            job,
            "screen_" + key[0] + "_" + str(key[1]),
            deck=key[0],
            stake=key[1],
            results=r,
        )
    # Use only the predeclared equally-sized first block for the pooled gain.
    aggregate = measure(
        [[row for v in samples.values() for row in v[i]] for i in (0, 1)],
        spec.objective,
        pair,
    )
    ci = aggregate["delta_ci95"]
    lower = ci[0] if ci else aggregate["delta"]
    return {
        "configurations": len(cells),
        "pairs_per_configuration": plan["transfer"],
        "rechecked": len(flagged),
        "negative_cells": adverse,
        "unresolved_cells": unresolved,
        "gold_by_deck": gold_by_deck,
        "mean_delta": statistics.mean(deltas),
        "gold_delta": statistics.mean(gold),
        "pooled_delta": aggregate["delta"],
        "ci95": ci,
        "passed": bool(
            within
            and lower > 0
            and statistics.mean(gold) >= 0
            and not adverse
            and not unresolved
        ),
    }


def advance(job, spec, result):
    """Host automatically runs all mandatory stages, including after a feasibility proposal."""
    if (
        not spec.universal
        or spec.kind not in ("cycle", "prototype")
        or result.get("failed")
        or not result.get("pair")
    ):
        return {}
    with store.read() as conn:
        direction = incumbent.latest(conn, job, "direction")
        pair = incumbent.latest(conn, job, "pair_manifest")
    if direction.get("operation") == "replicate" or result.get("replication"):
        return {}
    previous = store.events(job, "gate_decision", 1)
    if previous:
        return previous[0]["payload"]
    if pair["id"] != result["pair"]:
        raise ValueError("Mismatched completed experiment")
    for side in ("baseline", "candidate"):
        validate(pair[side], spec.objective)
    plan = register(job, spec, pair)

    def finish(reason, eligible=False, delta=None):
        outcome = {
            "eligible": eligible,
            "reason": reason,
            "pair": pair["id"],
            "delta": delta,
        }
        store.record_once(job, "gate_decision", **outcome)
        return outcome

    if plan["duplicate"]:
        return finish("Previously tested executable change")
    with store.read() as conn:
        if conn.execute(
            "select 1 from events where kind='withdrawn' and json_extract(payload,'$.id')=?",
            (pair["candidate"]["id"],),
        ).fetchone():
            return finish("Withdrawn player")
    feasible = stage_result(
        job,
        "feasibility",
        pair,
        lambda: {
            "passed": bool(
                result["within_budget"]
                and result["different_traces"]
                and result["candidate"]["n"] >= 8
            ),
            "match": result["match"],
        },
    )
    if not feasible["passed"]:
        return finish("Insufficient games, unchanged behaviour or excessive cost")
    # Survival nominates experiments when both sides have zero wins. It cannot activate them.
    if result["delta"] < 0 or (
        result["delta"] == 0
        and result["candidate"]["mean_ante"] <= result["baseline"]["mean_ante"]
    ):
        return finish("No exploratory improvement")

    def comparison():
        r = paired(job, spec, pair, "comparison", plan["comparison"])
        return r | {
            "passed": bool(
                r["within_budget"]
                and r["delta"] >= plan["minimum"]
                and r["different_traces"]
            )
        }

    if not stage_result(job, "comparison", pair, comparison)["passed"]:
        return finish("Controlled comparison below threshold")
    ablate(job, spec, pair)
    confirmation = stage_result(
        job, "confirmation", pair, lambda: confirm(job, spec, pair, plan)
    )
    if not confirmation["passed"]:
        return finish("Independent confirmation inconclusive")
    if not stage_result(job, "transfer", pair, lambda: transfer(job, spec, pair, plan))[
        "passed"
    ]:
        return finish("Transfer gain unconfirmed or protected cells regressed")
    return finish("Confirmed and transferred", True, confirmation["delta"])


def ablate(job, spec, pair):
    base, trial = pair["baseline"], pair["candidate"]
    changes = []
    if base["kind"] == trial["kind"] == "program":
        changes = [
            k for k in trial["program"] if base["program"][k] != trial["program"][k]
        ]
        if base["model"] != trial["model"]:
            changes.append("model")
        if len(changes) > 1:
            for key in changes:
                program = trial["program"].copy()
                if key != "model":
                    program[key] = base["program"][key]
                alt = builtin(
                    spec.objective,
                    Program.model_validate(program),
                    base["model"] if key == "model" else trial["model"],
                )
                reduced = pair | {
                    "candidate": alt,
                    "id": digest([base["id"], alt["id"]]),
                }
                stage_result(
                    job,
                    "without_" + key,
                    reduced,
                    lambda reduced=reduced, key=key: paired(
                        job, spec, reduced, "without_" + key, 16
                    ),
                )
    store.record_once(
        job,
        "attribution",
        changes=changes,
        scope="component" if changes else "whole player",
    )


def fixed_reference(job, spec, player, version):
    """Operator trend series only. Never used to select or train a candidate."""
    base = builtin(spec.objective)
    pair = {
        "id": digest([base["id"], player["id"]]),
        "baseline": base,
        "candidate": player,
    }
    cells = [(d, 8, [f"F{index:07d}"]) for index, d in enumerate(DECKS)]
    rows = games(job, spec, pair, "fixed_reference", cells, 0, "reference_game")
    result = measure(rows, spec.objective, pair)
    store.record_once(
        job,
        "reference_result",
        player_job=version,
        objective=spec.objective,
        reference=base["id"],
        player=player["id"],
        results=result,
    )


def monitor(job, spec, watch):
    if incumbent.selected(spec.objective) != watch["active"]:
        store.record_once(job, "canary", rollback=False, reason="Superseded")
        return
    try:
        pair = prior(watch["active"]["job"], spec.objective)
        result = paired(job, spec, pair, "canary", spec.games)
        revert = result["regression"] or not result["within_budget"]
        if not revert:
            fixed_reference(job, spec, pair["candidate"], watch["active"]["job"])
        store.record_once(
            job,
            "canary",
            rollback=revert,
            reason="Regression or budget breach" if revert else "Verified",
            results=result,
        )
    except (ValueError, RuntimeError, OSError, KeyError, IndexError) as exc:
        store.record_once(
            job,
            "canary",
            rollback=True,
            reason="Monitoring failed. " + type(exc).__name__,
        )


def evaluate_frozen_final(job, spec, current):
    """Explicit operator qualification. No research, promotion, or adaptive feedback."""
    if spec.kind != "final" or spec.games != 128 or spec.stake != 8:
        raise ValueError("Final protocol requires 128 Gold Stake games")
    trial = resolve(current, spec.objective)
    base = builtin(spec.objective, Program(samples=0))
    pair = {
        "baseline": base,
        "candidate": trial,
        "id": digest([base["id"], trial["id"]]),
    }
    seeds = evaluate.qualification_seeds(job, spec, pair["id"])
    store.record_once(
        job,
        "protocol",
        split="heldout",
        version=PROTOCOL,
        player=trial["id"],
        baseline=base["program"],
        candidate=trial.get("program"),
        candidate_kind=trial["kind"],
        model=trial.get("model"),
        seeds=seeds,
    )
    rows = games(job, spec, pair, "final", [(spec.deck, spec.stake, seeds)], 0, "game")
    result = measure(rows, spec.objective, pair)
    result["retain"] = False
    store.record_once(job, "results", split="heldout", **result)
