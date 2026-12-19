import pytest

from balatro_lab import portfolio, store


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "HOME", tmp_path)
    store.init()


def add_direction(job, family, question):
    store.log(
        job,
        "direction",
        family=family,
        subtrack="fixture",
        question=question,
    )


def complete(job):
    with store.db() as conn:
        conn.execute("update jobs set status='done' where id=?", (job,))


def test_portfolio_uses_development_measurements_and_keeps_novel_family(ledger):
    positive = store.submit(store.Spec(kind="cycle"))
    add_direction(positive, "search", "Compare sampled tree search")
    store.log(positive, "results", split="development", retain=True, regression=False)
    complete(positive)

    uncertain = store.submit(store.Spec(kind="prototype"))
    add_direction(uncertain, "value_learning", "Test a terminal value head")
    store.log(uncertain, "study_result", reviewable=False, failed=False)
    complete(uncertain)

    failed = store.submit(store.Spec(kind="prototype"))
    add_direction(failed, "rollout", "Test a learned rollout policy")
    with store.db() as conn:
        conn.execute("update jobs set status='failed' where id=?", (failed,))

    qualification = store.submit(store.Spec(kind="final", games=128))
    add_direction(qualification, "evolution", "Inspect sealed final performance")
    store.log(qualification, "results", split="heldout", retain=True)
    complete(qualification)

    result = portfolio.snapshot()
    assert result["families"]["search"]["measured_positive"] == 1
    assert result["families"]["value_learning"]["uncertain"] == 1
    assert result["families"]["rollout"]["failed"] == 1
    assert result["families"]["evolution"]["planned"] == 0
    assert "novel" in result["families"]
    assert sum(item["share"] for item in result["families"].values()) == pytest.approx(1)




