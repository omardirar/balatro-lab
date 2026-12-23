"""Host-side prototype driver. Never import a workspace or trust a reported metric."""

import json
import math
import os
import select
import subprocess
import tempfile
import time
from contextlib import contextmanager
from itertools import combinations
from statistics import median

from jackdaw.core import Game, Legality
from jackdaw.engine.actions import (
    Discard,
    PlayHand,
    SelectBlind,
    decode_action,
    encode_action,
)

from . import evaluate, store
from .arena import Arena
from .containment import sandbox_command, single
from .context import Context
from .protocol import strict_loads
from .search import plays

SORT = """def select(scores,k):
    return sorted(range(len(scores)), key=lambda i:(-scores[i],i))[:k]"""
GREEDY = """def decide(observation,actions,scores,model):
    for name in ('SelectBlind','CashOut','NextRound','SkipPack'):
        for i,a in enumerate(actions):
            if a[0]==name: return i
    return max(range(len(scores)),key=lambda i:scores[i])"""


@contextmanager
def machine(source, language="python", wheel=None):
    with (
        tempfile.TemporaryFile() as errors,
        subprocess.Popen(
            sandbox_command("prototype", False),
            env={"PATH": "/usr/bin"},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=errors,
            close_fds=True,
            bufsize=0,
        ) as proc,
    ):
        for stream in [proc.stdin, proc.stdout]:
            os.set_blocking(stream.fileno(), False)

        def exchange(message):
            data = memoryview(
                json.dumps(message, allow_nan=False, separators=(",", ":")).encode()
                + b"\n"
            )
            if len(data) > 2 << 20:
                raise ValueError("Oversized prototype input")
            end = time.monotonic() + 4
            output = bytearray()
            while True:
                left = end - time.monotonic()
                if left <= 0:
                    raise TimeoutError("Prototype response budget exceeded")
                readable, writable, _ = select.select(
                    [proc.stdout], [proc.stdin] if data else [], [], left
                )
                if readable:
                    part = os.read(proc.stdout.fileno(), 65536)
                    if not part:
                        raise ValueError(
                            "Prototype exited: "
                            + os.pread(
                                errors.fileno(),
                                600,
                                max(0, os.fstat(errors.fileno()).st_size - 600),
                            ).decode(errors="replace")
                        )
                    output.extend(part)
                    if len(output) > 65536:
                        raise ValueError("Oversized prototype response")
                    if b"\n" in output:
                        if data or output.count(b"\n") != 1 or output[-1] != 10:
                            raise ValueError("Unexpected prototype output")
                        return strict_loads(bytes(output))
                if writable:
                    data = data[os.write(proc.stdin.fileno(), data) :]

        try:
            if (
                exchange({"source": source, "language": language, "wheel": wheel})
                is not True
            ):
                raise ValueError("Prototype refused")
            yield lambda name, *args: exchange([name, args])
        finally:
            if proc.poll() is None:
                proc.kill()


def opening(deck, stake, seed):
    arena = Arena(deck, stake, seed)
    arena.step(SelectBlind())
    g = Game.from_player_view(arena.observe(), seed="PUBLIC")
    return [score for score, _ in plays(g)]


def ranking(spec, implementation, *, seedset=None):
    seedset = seedset or evaluate.seeds("development", spec.games)
    if len(seedset) != spec.games or len(set(seedset)) != spec.games:
        raise ValueError("Invalid prototype seed set")
    fixtures = [opening(spec.deck, spec.stake, s) for s in seedset]
    cases = [([], 0), ([0], 1), ([3, -1, 3, 3], 2), ([2, 1], 4)]
    times = [[], []]
    with machine(SORT) as base, machine(**implementation) as candidate:

        def check(fn, values, k):
            start = time.perf_counter_ns()
            result = fn("select", values, k)
            elapsed = time.perf_counter_ns() - start
            if (
                type(result) != list
                or any(type(i) != int for i in result)
                or result
                != sorted(range(len(values)), key=lambda i: (-values[i], i))[:k]
            ):
                raise ValueError(
                    f"Incorrect stable top-k on {values[:10]}, k={k}, returned {str(result)[:100]}"
                )
            return elapsed

        for values, k in cases:
            check(candidate, values, k)
        for i in range(9):
            for index in (i % 2, 1 - i % 2):
                fn = (base, candidate)[index]
                times[index].append(sum(check(fn, x, 8) for x in fixtures))
    a, b = map(median, times)
    return {
        "metric": "median round trip ns per batch",
        "baseline": a,
        "candidate": b,
        "speedup": a / b,
        "batches_ns": times,
        "positions": len(fixtures),
        "scores": sum(map(len, fixtures)),
        "tests": len(cases),
        "correct": True,
        "reviewable": b < a * 0.9 and sum(y < x for x, y in zip(*times)) >= 8,
    }


def observation(view, spec):
    g = Game.from_player_view(view, seed="PUBLIC")
    options = []
    for action in g.legal_actions(Legality.BALATROBOT):
        if isinstance(action, PlayHand):
            options.extend(
                (PlayHand(p), score)
                for score, p in plays(g)
                if not g.check(PlayHand(p))
            )
        elif isinstance(action, Discard):
            options.extend(
                (Discard(p), 0)
                for n in range(1, 6)
                for p in combinations(range(len(g.hand)), n)
                if not g.check(Discard(p))
            )
        else:
            options.append((action, 0))
    return options, [
        {
            "view": view,
            "context": Context(spec.deck, spec.stake, spec.objective).record(),
        },
        [encode_action(a) for a, _ in options],
        [score for _, score in options],
    ]


def play_isolated(spec, seed, player, scenario):
    from .competition import metrics
    from .planning import canonical_view

    current = metrics()
    model = player["fit"]
    planning = player["planning"]
    start = time.monotonic()

    def policy(view):
        view = canonical_view(view)
        if planning is not None:
            from .planning import search

            remaining = planning["game_node_budget"] - current["nodes"]
            minimum = (
                planning["simulations"]
                if planning["algorithm"] in ("uct", "puct")
                else planning["worlds"] * planning["branching"]
            )
            if remaining < minimum:
                current["fallbacks"] += 1
                from .search import Program, decide

                return decide(
                    view, Program(samples=0), spec.objective, allow_swap=False
                )
            context = Context(spec.deck, spec.stake, spec.objective).record()

            def rollout(observation, actions, scores):
                index = fn(
                    "decide",
                    {"view": observation, "context": context},
                    actions,
                    scores,
                    model,
                )
                if type(index) is not int or not 0 <= index < len(actions):
                    raise ValueError("Invalid planning rollout action index")
                return index

            def leaf_value(observation):
                estimate = fn(
                    "value",
                    {"view": observation, "context": context},
                    model,
                )
                if (
                    type(estimate) not in (int, float)
                    or not math.isfinite(estimate)
                    or abs(estimate) > 1_000_000
                ):
                    raise ValueError("Invalid planning leaf value")
                return estimate

            result = search(
                view,
                spec.objective,
                planning["algorithm"],
                worlds=planning["worlds"],
                depth=planning["search_depth"],
                simulations=planning["simulations"],
                width=planning["beam_width"],
                branching=planning["branching"],
                node_budget=min(planning["node_budget"], remaining),
                rollout_steps=planning["rollout_steps"],
                widening=planning["widening"],
                exploration=planning["exploration"],
                rollout=rollout,
                value_function=leaf_value,
                scenario_block=scenario,
            )
            current["nodes"] += result.metrics["nodes"]
            current["decisions"] += 1
            current["simulations"] += result.metrics["simulations"]
            current["seconds"] += result.metrics["seconds"]
            current["leaf_evaluations"] += result.metrics["leaf_evaluations"]
            current["value_cache_hits"] += result.metrics["value_cache_hits"]
            return decode_action(result.action)
        options, args = observation(view, spec)
        index = fn("decide", *args, model)
        if type(index) is not int or not 0 <= index < len(options):
            raise ValueError("Invalid action index")
        return options[index][0]

    with machine(**player["implementation"]) as fn:
        row, _ = evaluate.play((spec, seed, None, None, False), policy=policy)
    verified = single("verify", [[spec.model_dump(), seed, row["actions"]]])
    if verified != json.loads(json.dumps(row)):
        raise ValueError("Independent replay failed")
    return verified, time.monotonic() - start, current if planning else None


def agents(job, spec, implementation, model=None, *, planning=None, seedset=None):
    from . import competition as lab

    parent = lab.pinned(job, spec.objective)
    previous = store.events(job, "implementation", 1)
    attempt = previous[0]["payload"]["attempt"] if previous else 0
    candidate = lab.isolated(spec.objective, implementation, model, planning)
    direction = store.events(job, "direction", 1)
    d = direction[0]["payload"] if direction else {}
    replica = d.get("evidence_job") if d.get("operation") == "replicate" else None
    base = (
        lab.prior(replica, spec.objective)["baseline"]
        if replica
        else lab.resolve(parent, spec.objective)
    )
    if seedset is None and not spec.universal:
        seedset = evaluate.seeds("development", spec.games)
    result = lab.contest(
        job,
        spec,
        base,
        candidate,
        attempt=attempt,
        seedset=seedset,
        replication=replica,
    )
    result.pop("retain")
    result["reviewable"] = (
        result["local_retain"] and spec.games >= 32 and result["within_budget"]
    )
    return result
