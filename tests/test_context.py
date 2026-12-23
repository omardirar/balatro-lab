from itertools import product

from jackdaw.engine.actions import SelectBlind

from balatro_lab.arena import Arena
from balatro_lab.context import DECKS, FEATURES, Context
from balatro_lab.evaluate import audit_tape, play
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

        def net(rows, predictions=predictions):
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
    audit = audit_tape(args[0], args[1], game["actions"])["last_hand"]
    assert audit["chosen_low"] <= audit["best_low"][0]
    assert audit["actual"] >= audit["chosen_low"]


def test_universal_training_roster_is_balanced_and_pinned(tmp_path, monkeypatch):
    from collections import Counter

    from balatro_lab import store
    from balatro_lab.train import training_roster

    monkeypatch.setattr(store, "HOME", tmp_path)
    store.init()
    spec = Spec(universal=True)
    job = store.submit(spec)
    roster = training_roster(job, spec)
    assert list(map(list, roster)) == training_roster(job, spec)
    counts = Counter((deck, stake) for deck, stake, _ in roster)
    assert len(counts) == 120
    assert Counter(counts.values()) == {2: 90, 3: 30}
    current = {seed for _, _, seed in roster}
    future = {seed for _, _, seed in training_roster(store.submit(spec), spec)}
    assert len(current) == len(roster)
    assert all(seed.startswith("T") for seed in current | future)
    assert current.isdisjoint(future)
