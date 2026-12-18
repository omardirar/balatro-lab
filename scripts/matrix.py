"""Exercise full unassisted trajectories. These smoke seeds are outside all benchmark sets."""

from jackdaw.bridge.backend import DECK_FROM_BOT

from balatro_lab.evaluate import batch
from balatro_lab.search import Program
from balatro_lab.store import Spec

if __name__ == "__main__":
    items = [
        (Spec(deck=d.lower(), stake=i), f"MAT{i:05}", Program(samples=0), None, False)
        for d in DECK_FROM_BOT
        for i in range(1, 9)
    ]
    games = [row for row, _ in batch(Spec(workers=6), items)]
    assert len(games) == 120
    print(len(games), "complete runs", sum(r["steps"] for r in games), "steps")
