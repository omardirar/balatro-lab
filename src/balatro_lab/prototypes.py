"""Host-side prototype driver. Never import a workspace or trust a reported metric."""

import json
import os
import select
import subprocess
import tempfile
import time
from contextlib import contextmanager
from itertools import combinations
from statistics import median

from jackdaw.core import Game, Legality
from jackdaw.engine.actions import Discard, PlayHand, SelectBlind, encode_action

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


def ranking(spec, implementation):
    fixtures = [
        opening(spec.deck, spec.stake, s)
        for s in evaluate.seeds("development", spec.games)
    ]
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


def agents(job, spec, implementation, model=None):
    sides = []
    costs = []
    for label, program in [
        ("baseline", {"source": GREEDY}),
        ("candidate", implementation),
    ]:
        rows = []

        def policy(view, label=label):
            options, args = observation(view, spec)
            index = fn("decide", *args, model if label == "candidate" else None)
            if type(index) != int or not 0 <= index < len(options):
                raise ValueError("Invalid action index")
            return options[index][0]

        for seed in evaluate.seeds("development", spec.games):
            start = time.monotonic()
            with machine(**program) as fn:
                row, _ = evaluate.play((spec, seed, None, None, False), policy=policy)
            costs.append(time.monotonic() - start)
            clean = single("verify", [[spec.model_dump(), seed, row["actions"]]])
            if clean != json.loads(json.dumps(row)):
                raise ValueError("Independent replay failed")
            rows.append(clean)
            store.log(job, "study_game", side=label, **clean)
        sides.append(rows)
    result = evaluate.compare(*sides, spec.objective)
    return result | {
        "reviewable": result.pop("retain") and spec.games >= 32,
        "seconds": costs,
        "tests": len(costs),
    }
