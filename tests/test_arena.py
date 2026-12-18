from itertools import product

from jackdaw.bridge import SimBackend
from jackdaw.bridge.backend import DECK_FROM_BOT
from jackdaw.core import Game
from jackdaw.engine.actions import PlayHand, SelectBlind

from balatro_lab.arena import Arena
from balatro_lab.search import Program, decide, plays


def test_all_starts():
    for deck, stake in product(DECK_FROM_BOT, range(1, 9)):
        a = Arena(deck.lower(), stake, "TESTSEED")
        a.step(SelectBlind())
        v = a.observe()
        assert "TESTSEED" not in str(v)
        assert "rng" not in v and "seed" not in v["run"]
        assert v["run"]["stake"] == stake and v["run"]["back"] == DECK_FROM_BOT[deck]
        assert len(v["hand"]) > 0


def test_same_policy_on_bridge():
    direct = Arena("black", 8, "TESTSEED")
    shadow = Arena("black", 8, "TESTSEED", SimBackend())
    for a in (direct, shadow):
        a.step(SelectBlind())
        assert [c["front"] for c in a.observe()["hand"]] == [
            "H_A",
            "H_K",
            "D_Q",
            "S_9",
            "C_9",
            "C_5",
            "D_5",
            "C_4",
        ]
    g = Game.from_player_view(direct.observe(), seed="OTHER")
    scores = list(plays(g))
    assert len(scores) == 218
    assert decide(direct.observe(), Program(samples=0)) == PlayHand(max(scores)[1])
    for i in range(5):
        act = decide(direct.observe(), Program(samples=1))
        assert act == decide(shadow.observe(), Program(samples=1))
        direct.step(act)
        shadow.step(act)
        assert direct.game.chips == shadow.game.chips
        if direct.done("gold"):
            break


def test_endless_continues_beyond_win_screen():
    # Transition fixture only. No assisted game is sent to the experiment ledger.
    from jackdaw.engine.actions import CashOut, NextRound

    arena = Arena("red", 1, "ENDTEST")
    for _ in range(170):
        g = arena.game
        if g.won:
            break
        if g.phase == "selecting_hand":
            g.debug_set(chips=g.blind.chips - 1)
            arena.step(PlayHand((0, 1, 2, 3, 4)))
        else:
            arena.step(
                {
                    "shop": NextRound(),
                    "blind_select": SelectBlind(),
                    "round_eval": CashOut(),
                }[g.phase]
            )
    assert arena.done("gold") and not arena.done("endless")
    assert arena.game.ante == 9
    arena.step(CashOut())
    assert arena.game.phase == "shop"
