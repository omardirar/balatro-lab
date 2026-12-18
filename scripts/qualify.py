"""Compare settled BalatroBot views on every action with local game Lua."""

import hashlib
import json
import sys
import time
from importlib.metadata import version
from itertools import combinations
from pathlib import Path

from jackdaw.core import Game, Legality
from jackdaw.engine.actions import (
    BuyCard,
    CashOut,
    Discard,
    NextRound,
    OpenBooster,
    PickPackCard,
    PlayHand,
    SelectBlind,
    SkipPack,
)

from balatro_lab.arena import Arena
from balatro_lab.store import HOME

REF = HOME / "reference"
sys.path.insert(0, str(REF))
from balatro_bot.engine.client import EngineClient


def scripted(view, step):
    g = Game.from_player_view(view, seed="ORACLE")
    actions = g.legal_actions(Legality.BALATROBOT)
    if step == 1 and g.discards_left:
        return Discard((len(g.hand) - 1,))
    for cls in (
        SelectBlind,
        PlayHand,
        CashOut,
        BuyCard,
        OpenBooster,
        PickPackCard,
        SkipPack,
        NextRound,
    ):
        for action in actions:
            if isinstance(action, cls):
                if cls is PlayHand:
                    plays = (
                        PlayHand(p)
                        for n in range(1, 6)
                        for p in combinations(range(len(g.hand)), n)
                    )
                    return max(
                        (p for p in plays if g.check(p) is None),
                        key=lambda p: g.preview_play(p.card_indices, rolls="low").total,
                    )
                return action
    raise RuntimeError(actions)


def verify_rng(client, arena):
    # Referee-only introspection. No debug fields cross the policy boundary.
    local = arena.game.view("rng")
    reference = client.call("engine_debug_state")["rng"]
    if reference.pop("seed") != local["seed"]:
        raise ValueError("Seed mismatch")
    expected = {**local["streams"], "hashed_seed": local["hashed_seed"]}
    if reference.keys() != expected.keys():
        raise ValueError(reference.keys() ^ expected.keys())
    for stream, value in expected.items():
        if abs(reference[stream] - value) > 1e-13:
            raise ValueError((stream, reference[stream], value))


def check():
    assert (REF / "runtime/game_src/version.jkr").read_text().splitlines()[
        0
    ] == "1.0.1o-FULL"
    runs = []
    with EngineClient() as client:
        client.handle = client.call
        for deck, stake, seed in [
            ("black", 8, "TESTSEED"),
            ("red", 1, "ORACLE1"),
            ("plasma", 8, "ORACLE2"),
            ("erratic", 5, "ORACLE3"),
            ("yellow", 1, "ORACLE4"),
        ]:
            arena = Arena(deck, stake, seed, client)
            verify_rng(client, arena)
            checks = 1
            for i in range(120):
                if arena.done("gold"):
                    break
                arena.step(scripted(arena.observe(), i))
                verify_rng(client, arena)
                checks += 1
                if seed == "TESTSEED" and i == 0:
                    assert [c.front for c in arena.game.hand] == [
                        "H_A",
                        "H_K",
                        "D_Q",
                        "S_9",
                        "C_9",
                        "C_5",
                        "D_5",
                        "C_4",
                    ]
            b = arena.bridge
            run = {
                "deck": deck,
                "stake": stake,
                "seed": seed,
                "methods": b.methods,
                "explained": b.explained,
                "reconciled": b.reconciled,
                "terminal": arena.done("gold"),
                "rng_checks": checks,
            }
            if not run["terminal"] or b.reconciled or set(b.explained) - {"S11"}:
                raise ValueError(run)
            print(run, flush=True)
            runs.append(run)
    report = {
        "engine": version("jackdaw"),
        "game": "1.0.1o-FULL",
        "runs": runs,
        "script": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    (HOME / f"qualified-{time.time_ns()}.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    check()
