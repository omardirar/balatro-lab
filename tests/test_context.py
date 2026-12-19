from itertools import product

from jackdaw.engine.actions import SelectBlind

from balatro_lab.arena import Arena
from balatro_lab.context import DECKS, FEATURES, Context
from balatro_lab.evaluate import play
from balatro_lab.search import Program, decide
from balatro_lab.store import Spec
from balatro_lab.train import validate_rows


def test_context_reaches_search_and_training_on_every_configuration():
    predicted = 0
    for i, stake in product(range(len(DECKS)), range(1, 9)):
        arena = Arena(DECKS[i], stake, "CONTEXT")
        arena.step(SelectBlind())
        view = arena.observe()
        examples = []
        predictions = []

        def net(rows):
            predictions.extend(rows)
            return [0] * len(rows)

        decide(view, Program(samples=0), "endless", net=net, examples=examples)
        rows, label = examples[0]
        assert not predictions or rows == predictions
        predicted += bool(predictions)
        assert len(rows[0]) == FEATURES
        assert rows[0][10:13] == [i, stake - 1, 1]
        assert rows[0][13:20] == [float(stake >= n) for n in range(2, 9)]
        assert validate_rows([(rows, label, 0)])
    assert predicted > 0


def test_context_survives_replay():
    args = Spec(deck="green", stake=8), "CONTEXT", Program(samples=0), None, False
    game, _ = play(args)
    assert game["context"] == Context("green", 8, "gold").record()
    assert play(args, tape=game["actions"])[0] == game
