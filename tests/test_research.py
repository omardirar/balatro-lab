import pytest

from balatro_lab import store as s
from balatro_lab.evaluate import compare, play, seeds, wilson
from balatro_lab.search import Program
from balatro_lab.train import score_model, train


def test_splits():
    assert (
        len(
            {
                seed
                for split in ("training", "development", "heldout")
                for seed in seeds(split, 128)
            }
        )
        == 384
    )
    assert wilson(0, 10)[1] > 0.27
    row = {"ante": 1, "won": False, "total": 100, "peak": 20, "build": []}
    loss = [row] * 10
    win = [dict(row, won=True)] * 10
    assert compare(loss, win, "gold")["retain"]
    assert compare(win, loss, "gold")["regression"]
    assert not compare(win, loss, "endless")["retain"]


def test_paired_comparisons_report_metric_appropriate_intervals():
    baseline = [
        {"won": False, "ante": ante, "total": 100, "peak": 20, "build": []}
        for ante in (2, 3, 4, 5)
    ]
    candidate = [
        {"won": index == 1, "ante": ante, "total": 100, "peak": 20, "build": []}
        for index, ante in enumerate((3, 3, 6, 5))
    ]
    gold = compare(baseline, candidate, "gold")
    endless = compare(baseline, candidate, "endless")
    assert gold["metric"] == "won"
    assert gold["delta_ci95"][0] < 0 < gold["delta_ci95"][1]
    assert gold["delta_interval_method"] == "paired t interval"
    assert endless["metric"] == "ante"
    assert endless["delta_ci95"][0] < endless["delta"] < endless["delta_ci95"][1]
    assert endless["delta_interval_method"] == "paired t interval"


def test_repeatable():
    args = (s.Spec(), "DEVLIVE", Program(samples=1), None, False)
    assert play(args) == play(args)


@pytest.mark.native
def test_resume_training(tmp_path, monkeypatch):
    monkeypatch.setattr(s, "HOME", tmp_path)
    monkeypatch.setattr("balatro_lab.train.HOME", tmp_path)
    s.init()
    spec = s.Spec(epochs=2, device="cpu", workers=1, games=2)
    job = s.submit(spec)
    original = s.log

    def interrupt(*args, **kwargs):
        original(*args, **kwargs)
        if args[1] == "checkpoint":
            raise InterruptedError

    import pytest

    with monkeypatch.context() as m:
        m.setattr("balatro_lab.train.log", interrupt)
        with pytest.raises(InterruptedError):
            train(job, spec, Program(samples=0))
    train(job, spec, Program(samples=0))
    assert s.events(job, "resumed")[0]["payload"]["epoch"] == 1
    assert len(s.events(job, "checkpoint")) == 2
    assert len(score_model(job, [[1] * 10])) == 1


def test_rule_interpreter():
    import pytest
    from jackdaw.core import Game

    from balatro_lab.search import Rule, weight

    def rule(text):
        return Rule(when="early", action="joker", formula=text, weight=1)

    for text in (
        "__import__('os')",
        "cash.real",
        "seed",
        "2**4",
        "cash/0",
        "cash/hands",
        "cash/100",
        "-float('inf')",
    ):
        with pytest.raises(ValueError):
            rule(text)
    g = Game.new("b_red", 8, "TESTSEED")
    assert weight(Program(rules=[rule("1 - 0.1 * ante")]), g, "joker") == 0.9
    assert weight(Program(rules=[rule("min(1, cash / 3)")]), g, "joker") == 1
