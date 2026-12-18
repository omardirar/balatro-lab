"""Trusted execution only. Policies receive a detached public document."""

from secrets import randbits

from jackdaw.bridge import LiveAdapter, LiveBackend
from jackdaw.core import Game
from jackdaw.engine.actions import GamePhase

from .store import HOME


class Arena:
    def __init__(self, deck, stake, seed, backend=None):
        self.__key = randbits(64)
        self.bridge = None
        if backend is None:
            self._game = Game.new("b_" + deck, stake, seed)
        else:
            self.bridge = LiveAdapter(
                LiveBackend() if backend == "live" else backend,
                bundle_dir=HOME / "divergences",
            )
            self.bridge.reset("b_" + deck, stake, seed)

    @property
    def game(self):
        return self.bridge.game if self.bridge else self._game

    def observe(self):
        return self.game.player_view(self.__key)

    def step(self, action):
        (self.bridge or self.game).step(action)

    def done(self, objective):
        return self.game.phase == GamePhase.GAME_OVER or (
            objective == "gold" and self.game.won
        )
