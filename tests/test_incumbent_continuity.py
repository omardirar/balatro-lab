"""Regression checks for the first cycle after a development promotion."""

import pytest

from balatro_lab import evaluate, incumbent, records, scientist, store
from balatro_lab.search import Program


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "HOME", tmp_path)
    store.init()


def retained_cycle(*, universal, trained):
    """Insert a measured parent without running a model, simulator or worker."""
    job = store.submit(store.Spec(universal=universal, games=8))
    model = job if trained else None
    program = Program(reserve=4).model_dump()
    loss = {"won": False, "ante": 1, "total": 20, "peak": 20, "build": []}
    win = dict(loss, won=True, ante=8)
    result = evaluate.compare([loss] * 8, [win] * 8, "gold")
    if universal:
        result["transfer"] = {"passed": True}
    store.log(job, "protocol", split="development", candidate=program, model=model)
    store.log(job, "results", split="development", **result)
    store.log(
        job,
        "finding",
        key="gold/red/8",
        retained=True,
        results=result,
        model=model,
        program=program,
        next_hypothesis="Raise reserve by a dollar.",
    )
    with store.db() as conn:
        conn.execute("update jobs set status='done' where id=?", (job,))
    return job


@pytest.mark.parametrize(
    "universal,trained", [(True, False), (True, True), (False, True)]
)
def test_compare_after_retention_and_restart(ledger, monkeypatch, universal, trained):
    parent = retained_cycle(universal=universal, trained=trained)
    spec = store.Spec(universal=universal, games=8)
    job = store.submit(spec)
    proposal = scientist.Proposal(
        hypothesis="Raise the reserve by one dollar.",
        tool="compare",
        samples=2,
        beam=2,
        reserve=5,
        rules=[],
    )
    monkeypatch.setattr(scientist, "qualification", lambda: "fixture")
    monkeypatch.setattr(scientist, "regression", lambda job: None)

    def propose(job, prompt, schema, validate):
        assert schema is scientist.Proposal
        validate(proposal)
        return proposal

    monkeypatch.setattr(scientist, "ask", propose)

    def observe(job, spec, base, trial, model, base_model, *, replication):
        assert (base.reserve, trial.reserve) == (4, 5)
        assert model == base_model == (parent if trained else None)
        raise InterruptedError("evaluation boundary")

    monkeypatch.setattr(scientist, "evaluate", observe)
    for _ in range(2):
        with pytest.raises(InterruptedError, match="evaluation boundary"):
            scientist.run(job, spec)
    assert len(store.events(job, "incumbent")) == 1
    assert len(store.events(job, "proposal")) == 1
    if universal:
        assert records.detail(job)["parent_model"] == parent


def test_withdrawal_preserves_history_but_excludes_parent(ledger):
    parent = retained_cycle(universal=True, trained=True)
    assert incumbent.selected("gold")["job"] == parent
    incumbent.withdraw(parent)
    assert incumbent.selected("gold") == {}
    assert scientist.history("gold/red/8", retained=True) == []
    assert len(scientist.history("gold/red/8")) == 1
    assert records.overview()["incumbent"] is None
    assert records.detail(parent)["decision"] == "withdrawn"
