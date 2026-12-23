"""Versioned paired experiments. Only summaries go to the scientist."""

import hashlib
import json
import math
import secrets
import statistics
from collections import Counter, defaultdict
from importlib.metadata import version
from itertools import batched, combinations

from jackdaw.engine.actions import (
    PlayHand,
    SwapJokersRight,
    decode_action,
    encode_action,
)

from . import store
from .arena import Arena
from .containment import invoke
from .context import DECKS, Context
from .search import decide, plays
from .store import HOME, ROOT, events, log, record_once

PROTOCOL = "paired-v1"


def seeds(split, n):
    prefix = {"training": "T", "development": "D", "heldout": "H"}[split]
    # Distinct domains and no collisions within the first 128 games.
    return [
        prefix
        + hashlib.sha256(f"{PROTOCOL}/{split}/{i}".encode()).hexdigest()[:7].upper()
        for i in range(n)
    ]


def replication_seeds(job, n):
    """Fresh paired development seeds, isolated by replication job id."""
    if type(job) is not int or job < 1 or type(n) is not int or not 1 <= n <= 128:
        raise ValueError("Invalid replication seed request")
    return [
        "R"
        + hashlib.sha256(f"{PROTOCOL}/replication/{job}/{i}".encode())
        .hexdigest()[:7]
        .upper()
        for i in range(n)
    ]


def qualification_seeds(job, spec, pair):
    """Freeze one external evaluation before issuing fresh non-adaptive draws."""
    if spec.kind != "final" or spec.stake != 8 or spec.games != 128:
        raise ValueError("Only a complete final may draw sealed seeds")
    freeze = {
        "split": "heldout",
        "pair": pair,
        "spec": spec.model_dump(),
        "version": PROTOCOL,
    }
    with store.db() as c:
        saved = c.execute("select spec from jobs where id=?", (job,)).fetchone()
        if not saved or store.Spec.model_validate_json(saved[0]) != spec:
            raise ValueError("Final job mismatch")
        old = c.execute(
            "select payload from events where job=? and kind='sealed_block'", (job,)
        ).fetchone()
        if old:
            prior = json.loads(old[0])
            values = prior.pop("seeds")
            if prior != freeze or len(values) != 128 or len(set(values)) != 128:
                raise ValueError("Final identity changed after draw")
            return values
        used = set(seeds("heldout", 128))
        for row in c.execute("select payload from events where kind='sealed_block'"):
            used.update(json.loads(row[0])["seeds"])
        values = []
        while len(values) < 128:
            key = "H" + secrets.token_hex(4)[:7].upper()
            if key not in used:
                values.append(key)
                used.add(key)
        store.record(c, job, "sealed_block", freeze | {"seeds": values})
        return values


def qualification():
    digest = hashlib.sha256((ROOT / "scripts/qualify.py").read_bytes()).hexdigest()
    for path in sorted(HOME.glob("qualified-*.json"), reverse=True):
        report = json.loads(path.read_text())
        if (
            report["engine"] == version("jackdaw")
            and report["script"] == digest
            and len(report["runs"]) == 5
            and all(r["terminal"] and not r["reconciled"] for r in report["runs"])
        ):
            return path.name
    raise RuntimeError("Run scripts/qualify.py against this build before experiments")


def play(args, tape=None, *, policy=None):
    spec, seed, program, model, collect = args
    arena = Arena(spec.deck, spec.stake, seed)
    net = None
    if model:
        from .train import predictor

        net = predictor(model)
    examples = [] if collect else None
    trace = []
    totals = defaultdict(float)
    cash = []
    swapped = False
    peak = 0
    for _ in range(1800):
        if arena.done(spec.objective):
            break
        act = (
            decode_action(tape[len(trace)])
            if tape is not None
            else policy(arena.observe())
            if policy is not None
            else decide(
                arena.observe(),
                program,
                spec.objective,
                not swapped,
                net,
                examples,
                learning=collect and spec.training.target == "continuation",
                scenario=spec.scenario,
            )
        )
        if policy is not None and arena.game.check(act) is not None:
            raise ValueError(
                "Policy selected an action illegal in the trusted live state"
            )
        swapped = isinstance(act, SwapJokersRight)
        ante = arena.game.ante
        arena.step(act)
        trace.append(encode_action(act))
        if isinstance(act, PlayHand) and arena.game.last_score:
            score = arena.game.last_score.total
            peak = max(peak, score)
            totals[ante] += score
        if trace[-1][0] == "CashOut":
            cash.append(arena.game.dollars)
    if not arena.done(spec.objective):
        raise RuntimeError("Step budget exceeded, trial censored")
    g = arena.game
    return {
        "seed": seed,
        "context": Context(spec.deck, spec.stake, spec.objective).record(),
        "deck": spec.deck,
        "stake": spec.stake,
        "won": g.won,
        "ante": g.ante,
        "round": g.round,
        "total": sum(totals.values()),
        "peak": peak,
        "scaling": dict(totals),
        "cash": cash,
        "build": [c.key for c in g.jokers],
        "steps": len(trace),
        "actions": trace,
    }, examples


def audit_tape(spec, seed, tape):
    """Expose the last hand's simulator previews and the last visible shop decision."""
    arena = Arena(spec.deck, spec.stake, seed)
    last_hand = None
    last_shop = None
    terminal_play = max(
        (i for i, entry in enumerate(tape) if entry[0] == "PlayHand"), default=-1
    )
    for i, entry in enumerate(tape):
        game = arena.game
        action = decode_action(entry)
        if i == terminal_play:
            view = arena.observe()
            last_hand = {
                "step": i,
                "ante": game.ante,
                "blind": view["blind"].get("name"),
                "target": max(0, game.blind.chips - game.chips),
                "hands_left": game.hands_left,
                "discards_left": game.discards_left,
                "hand": [card["front"] for card in view["hand"]],
                "chosen": entry,
                "chosen_low": None,
                "best_low": None,
            }
        elif game.phase == "shop":
            last_shop = {
                "step": i,
                "ante": game.ante,
                "cash": game.dollars,
                "options": [
                    {"key": card.key, "cost": card.cost, "rental": card.rental}
                    for card in game.shop_jokers
                ],
                "jokers": [card.key for card in game.jokers],
                "chosen": entry,
            }
        if last_hand and last_hand["step"] == i:
            # Reconstruct only from public state. The real draw order never enters preview search.
            from jackdaw.core import Game

            visible = Game.from_player_view(view, seed="AUDIT")
            last_hand["chosen_low"] = visible.preview_play(
                action.card_indices, rolls="low"
            ).total
            score, cards = max(plays(visible), default=(0, ()))
            last_hand["best_low"] = [score, cards]
        arena.step(action)
        if last_hand and last_hand["step"] == i and game.last_score:
            last_hand["actual"] = game.last_score.total
    return {"last_hand": last_hand, "last_shop": last_shop}


def batch(spec, items):
    """Model output, including tapes, is untrusted. A clean process replays every game."""
    from .train import model_input

    if not items:
        return
    models = {str(k): model_input(k) for k in {i[3] for i in items} if k}
    entries = [
        (sp.model_dump(), seed, p.model_dump(), model, collect)
        for sp, seed, p, model, collect in items
    ]
    request = {"items": entries, "models": models, "workers": spec.workers}
    outputs = zip(items, invoke("play", request), strict=True)
    for chunk in batched(outputs, 16):
        checks = []
        for (sp, seed, _, _, collect), (game, examples) in chunk:
            if (
                game["seed"] != seed
                or not 1 <= len(game["actions"]) <= 1800
                or (not collect and examples is not None)
            ):
                raise ValueError("Compute returned an unexpected trajectory")
            checks.append([sp.model_dump(), seed, game["actions"]])
        for (_, (game, examples)), verified in zip(
            chunk, invoke("verify", checks), strict=True
        ):
            if verified != game:
                raise ValueError("Independent replay disagrees with game evidence")
            yield verified, examples


def wilson(w, n):
    p = w / n
    z = 1.95996398454
    center = p + z * z / (2 * n)
    half = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n)
    return [
        max(0, (center - half) / (1 + z * z / n)),
        min(1, (center + half) / (1 + z * z / n)),
    ]


def summary(rows):
    n = len(rows)
    wins = sum(r["won"] for r in rows)
    mean = lambda k: statistics.mean(r[k] for r in rows)
    pairs = Counter(
        " + ".join(p) for r in rows for p in combinations(sorted(r["build"]), 2)
    )
    return {
        "n": n,
        "wins": wins,
        "win_rate": wins / n,
        "ci95": wilson(wins, n),
        "mean_ante": mean("ante"),
        "ante_sd": statistics.pstdev(r["ante"] for r in rows),
        "max_ante": max(r["ante"] for r in rows),
        "failures": dict(Counter(r["ante"] for r in rows if not r["won"])),
        "mean_score": mean("total"),
        "peak": max(r["peak"] for r in rows),
        "common_pairs": pairs.most_common(5),
    }


def compare(base, trial, objective):
    metric = "won" if objective == "gold" else "ante"
    d = [b[metric] - a[metric] for a, b in zip(base, trial, strict=True)]
    up = sum(x > 0 for x in d)
    down = sum(x < 0 for x in d)
    n = up + down
    p = min(1, 2 * sum(math.comb(n, i) for i in range(min(up, down) + 1)) / 2**n)
    # Test the paired mean for Endless. Count assignment signs exactly for the
    # bounded integer differences, retaining the sign test as a diagnostic.
    mean_p = p
    if objective == "endless" and any(d):
        if len(d) <= 128:
            mass = Counter({0: 1})
            for diff in d:
                if diff:
                    nxt = Counter()
                    for previous, count in mass.items():
                        nxt[previous + diff] += count
                        nxt[previous - diff] += count
                    mass = nxt
            mean_p = sum(
                count for diff, count in mass.items() if abs(diff) >= abs(sum(d))
            ) / sum(mass.values())
        else:
            mean_p = math.erfc(abs(sum(d)) / math.sqrt(2 * sum(x * x for x in d)))
    spread = statistics.stdev(d) if len(d) > 1 else 0.0
    delta = statistics.mean(d)
    if spread == 0:
        delta_ci = None
        interval_method = "unavailable: zero observed paired variance"
    else:
        # Conservative two-sided t critical values for small paired samples.
        # Above 30 degrees of freedom, 2.042 remains slightly wider than exact.
        critical = (
            12.706,
            4.303,
            3.182,
            2.776,
            2.571,
            2.447,
            2.365,
            2.306,
            2.262,
            2.228,
            2.201,
            2.179,
            2.160,
            2.145,
            2.131,
            2.120,
            2.110,
            2.101,
            2.093,
            2.086,
            2.080,
            2.074,
            2.069,
            2.064,
            2.060,
            2.056,
            2.052,
            2.048,
            2.045,
            2.042,
        )
        tcrit = critical[min(max(1, len(d) - 1), len(critical)) - 1]
        half = tcrit * spread / math.sqrt(len(d))
        delta_ci = [delta - half, delta + half]
        interval_method = "paired t interval"
    return {
        "metric": metric,
        "delta": delta,
        "delta_ci95": delta_ci,
        "delta_interval_method": interval_method,
        "better": up,
        "worse": down,
        "sign_p": p,
        "mean_p": mean_p,
        "test": "paired sign"
        if objective == "gold"
        else "paired mean sign-flip"
        if len(d) <= 128
        else "paired mean normal approximation",
        "regression": delta < 0 and mean_p < 0.05,
        "retain": delta > 0 and mean_p < 0.05,
        "baseline": summary(base),
        "candidate": summary(trial),
    }


def universal_gate(job, spec, base, trial, model, base_model):
    """Legacy diagnostic only. Selection requires competition.advance."""
    from . import competition as lab

    record_once(
        job,
        "diagnostic_pair",
        baseline=lab.builtin(spec.objective, base, base_model)["id"],
        candidate=lab.builtin(spec.objective, trial, model)["id"],
    )
    completed = {
        (e["payload"]["deck"], e["payload"]["stake"]): e["payload"]
        for e in events(job, "transfer", 120)
    }
    cells = [(deck, stake) for deck in DECKS for stake in range(1, 9)]
    blocks = {(d, s): lab.block(job, "diagnostic", d, s, 4) for d, s in cells}
    for chunk in batched([cell for cell in cells if cell not in completed], 4):
        items = [
            (
                spec.model_copy(update={"deck": deck, "stake": stake}),
                seed,
                program,
                weights,
                False,
            )
            for deck, stake in chunk
            for program, weights in ((base, base_model), (trial, model))
            for seed in blocks[deck, stake]
        ]
        games = (game for game, _ in batch(spec, items))
        for (deck, stake), rows in zip(chunk, batched(games, 8), strict=True):
            result = compare(rows[:4], rows[4:], spec.objective)
            payload = {
                "deck": deck,
                "stake": stake,
                "seeds": blocks[deck, stake],
                "results": result,
            }
            log(job, "transfer", **payload)
            completed[deck, stake] = payload
    losses = [
        [deck, stake, completed[deck, stake]["results"]["delta"]]
        for deck, stake in cells
        if completed[deck, stake]["results"]["delta"] < 0
    ]
    return {
        "configurations": len(cells),
        "pairs_per_configuration": 4,
        "negative_cells": losses,
        "passed": not losses
        and any(p["results"]["delta"] > 0 for p in completed.values()),
    }


def evaluate(job, spec, base, trial, model=None, base_model=None, *, replication=None):
    split = "heldout" if spec.kind == "final" else "development"
    if split == "heldout" and (spec.games != 128 or spec.stake != 8):
        raise ValueError("Final protocol requires 128 games at stake 8")
    if replication is not None and split != "development":
        raise ValueError("Replication requires development")
    from . import competition as lab

    parent = store.events(job, "incumbent", 1)
    current = parent[0]["payload"] if parent else {}
    use_pair = (
        spec.kind == "cycle" and (spec.universal or current.get("id") or replication)
    ) or (spec.kind == "benchmark" and current.get("id"))
    seedset = (
        replication_seeds(job, spec.games)
        if replication
        else lab.block(job, "screen", spec.deck, spec.stake, spec.games)
        if use_pair
        else qualification_seeds(
            job,
            spec,
            lab.digest(
                [
                    lab.builtin(spec.objective, base, base_model)["id"],
                    lab.builtin(spec.objective, trial, model)["id"],
                ]
            ),
        )
        if split == "heldout"
        else seeds(split, spec.games)
    )
    record_once(
        job,
        "protocol",
        version=PROTOCOL,
        context=Context(spec.deck, spec.stake, spec.objective).record(),
        replication=replication,
        split=split,
        seeds=seedset,
        baseline=base.model_dump(),
        baseline_kind=current.get("kind", "program")
        if use_pair and not replication
        else "program",
        parent_id=current.get("id") if use_pair and not replication else None,
        base_model=base_model,
        candidate=trial.model_dump(),
        model=model,
    )
    if use_pair:
        if replication:
            frozen = lab.prior(replication, spec.objective)
            baseline, candidate = frozen["baseline"], frozen["candidate"]
        else:
            baseline = (
                lab.resolve(current, spec.objective)
                if current
                else lab.builtin(spec.objective, base, base_model)
            )
            candidate = lab.builtin(spec.objective, trial, model)
        result = lab.contest(
            job, spec, baseline, candidate, seedset=seedset, replication=replication
        )
        record_once(job, "results", split=split, **result)
        return result
    previous = {
        (e["payload"]["side"], e["payload"]["seed"]): e["payload"]
        for e in events(job, "game", 1000)
    }
    keys = [
        (s, seed)
        for seed in seedset
        for s in ("baseline", "candidate")
        if (s, seed) not in previous
    ]
    items = [
        (
            spec,
            seed,
            base if s == "baseline" else trial,
            base_model if s == "baseline" else model,
            False,
        )
        for s, seed in keys
    ]
    for key, (row, _) in zip(keys, batch(spec, items), strict=True):
        previous[key] = row
        log(job, "game", side=key[0], progress=len(previous) / (2 * spec.games), **row)
    results = compare(
        *[[previous[s, seed] for seed in seedset] for s in ("baseline", "candidate")],
        spec.objective,
    )
    results["different_traces"] = sum(
        previous["baseline", seed]["actions"] != previous["candidate", seed]["actions"]
        for seed in seedset
    )
    if split == "development":
        from .portfolio import adjust_comparison

        results = adjust_comparison(job, results)
    record_once(job, "results", split=split, **results)
    return results
