import pytest

from balatro_lab import autonomy, store
from balatro_lab.evaluate import universal_gate
from balatro_lab.search import Program


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "HOME", tmp_path)
    store.init()


def direction(**updates):
    return autonomy.Direction(
        **(
            {
                "direction": "Improve economy",
                "question": "Do lower costs improve win probability?",
                "rationale": "Failure traces show insufficient scoring options in early shops.",
                "deck": "painted",
                "stake": 4,
                "objective": "endless",
                "operation": "compare",
                "games": 12,
            }
            | updates
        )
    )


def test_controls_resume_the_same_cycle(ledger, monkeypatch):
    monkeypatch.setattr(autonomy, "pick", lambda previous: direction())
    autonomy.control("start")
    autonomy.refill()
    first = autonomy.control("pause")
    assert store.claim() is None
    assert first["phase"] == "paused"
    assert autonomy.control("resume")["job"] == first["job"]
    job, spec = store.claim()
    assert (spec.deck, spec.stake, spec.objective, spec.games) == (
        "painted",
        4,
        "endless",
        12,
    )
    assert spec.universal
    assert autonomy.control("stop")["job_status"] == "cancelled"
    assert (
        store.events(job, "direction")[0]["payload"]["question"] == direction().question
    )


def test_plan_cannot_enqueue_after_pause(ledger, monkeypatch):
    def pause_during_inference(previous):
        autonomy.control("pause")
        return direction()

    monkeypatch.setattr(autonomy, "pick", pause_during_inference)
    autonomy.control("start")
    autonomy.refill()
    assert not store.events(kind="queued")
    with store.read() as db:
        assert autonomy.session(db)["mode"] == "paused"


def test_replication_only_reuses_matching_development_evidence(ledger):
    with pytest.raises(ValueError, match="needs an evidence_job"):
        autonomy.validate_direction(direction(operation="replicate"))
    final = store.submit(store.Spec(kind="final", games=128))
    with store.db() as db:
        db.execute("update jobs set status='done' where id=?", (final,))
    with pytest.raises(ValueError, match="completed development"):
        autonomy.validate_direction(
            direction(operation="replicate", evidence_job=final)
        )


def test_transfer_gate_keeps_all_cells_and_rejects_observed_loss(ledger, monkeypatch):
    spec = store.Spec(universal=True)
    job = store.submit(spec)
    base, candidate = Program(), Program(shop="build")
    calls = []

    def batch(_spec, items):
        calls.extend(items)
        for config, _, program, _, _ in items:
            won = config.deck == "black" and config.stake == 8 and program == base
            yield {"won": won, "ante": 2, "total": 100, "peak": 80, "build": []}, None

    monkeypatch.setattr("balatro_lab.evaluate.batch", batch)
    first = universal_gate(job, spec, base, candidate, None, None)
    assert first["configurations"] == 120
    assert first["negative_cells"] == [["black", 8, -1]]
    assert not first["passed"]
    assert len(calls) == 960
    assert universal_gate(job, spec, base, candidate, None, None) == first
    assert len(calls) == 960
