"""Play on an isolated, already-running local BalatroBot profile."""

import os

from jackdaw.engine.actions import SwapJokersRight

from balatro_lab.arena import Arena
from balatro_lab.search import Program, decide


def main():
    os.environ["NO_PROXY"] = "127.0.0.1"
    a = Arena("black", 8, "TESTSEED", "live")
    policy = Program()
    swap = True
    for step in range(1800):
        if a.done("gold"):
            print("Finished", step, a.game.ante, a.game.won)
            return
        action = decide(a.observe(), policy, allow_swap=swap)
        a.step(action)
        swap = not isinstance(action, SwapJokersRight)
    raise RuntimeError("Step limit reached")


if __name__ == "__main__":
    main()
