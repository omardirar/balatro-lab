"""Check reporting, training and research boundaries without a native worker."""

import json
import shutil
from unittest.mock import patch

import pytest

from balatro_lab import (
    autonomy,
    evaluate,
    live,
    notebook,
    ollama,
    portfolio,
    records,
    search,
    store,
    train,
)


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "HOME", tmp_path)
    monkeypatch.setattr(train, "HOME", tmp_path)
    store.init()
    notebook.initialize()


def completed_study(family, measurement):
    job = store.submit(store.Spec(kind="prototype", games=8))
    store.log(job, "direction", family=family, question="A controlled comparison")
    store.log(job, "study_protocol", split="development")
    store.log(job, "study_result", **measurement)
    with store.db() as conn:
        conn.execute("update jobs set status='done' where id=?", (job,))
        store.record(conn, job, "done", {"seconds": 1})
    return job


def test_execution_measurement_and_promotion_stay_distinct(ledger):
    completed_study(
        "runtime", {"metric": "runtime", "speedup": 1.5, "reviewable": True}
    )
    result = evaluate.compare(
        [{"won": True, "ante": 8, "total": 100, "peak": 20, "build": []}] * 8,
        [{"won": False, "ante": 1, "total": 10, "peak": 5, "build": []}] * 8,
        "gold",
    )
    regression = completed_study("search", result)
    failure = completed_study("rollout", {"failed": True})
    families = portfolio.snapshot()["families"]
    assert (
        families["rollout"]["failed"] == families["search"]["measured_regression"] == 1
    )
    assert families["runtime"]["measured_positive"] == 0
    assert records.overview()["recap"]["runtime"] == 1
    assert live.frame()["state"]["last_success"]["job"] == regression
    assert live.frame()["state"]["last_failure"]["job"] == failure
    notebook.make_digest(manual=True)
    digest = notebook.entries("digest")["items"][0]
    assert digest["runs"] == 2 and digest["failures"] == [failure]
    assert digest["regressions"] == [regression]


def test_discarded_revision_never_supplies_research_tapes(ledger):
    job = completed_study(
        "search", {"match": "ok", "metric": "won", "implementation_attempt": 1}
    )
    for m in ("wrong", "ok"):
        store.log(
            job,
            "study_game",
            side="candidate",
            match=m,
            build=[m],
            won=False,
            ante=1,
            cash=[],
            actions=[],
        )
    assert [t["build"] for t in autonomy.evidence(job)["tapes"]] == [["ok"]]
    assert [r["match"] for r in records.detail(job)["games"]] == ["ok"]


def test_disk_preflight_precedes_inference(ledger):
    autonomy.control("start")
    with (
        patch.object(
            shutil, "disk_usage", return_value=shutil._ntuple_diskusage(100, 100, 0)
        ),
        patch.object(autonomy, "pick") as planner,
    ):
        autonomy.refill()
        planner.assert_not_called()
    assert live.frame()["state"]["mode"] == "paused"


def test_selected_model_profiles_stay_local(ledger):
    path = store.HOME / "models.json"
    path.write_text(json.dumps({"planner": "qwen3.5:4b", "warm": True}))
    assert ollama.profiles()["planner"] == "qwen3.5:4b"
    path.write_text(json.dumps({"coder": "unapproved"}))
    with pytest.raises(ValueError):
        ollama.profiles()


def test_training_resumes_completed_decisions(ledger, monkeypatch):
    spec = store.Spec(kind="train", games=2)
    job = store.submit(spec)
    calls = []

    def resumed(spec, items):
        for _, seed, *_ in items:
            calls.append(seed)
            if len(calls) == 2:
                raise InterruptedError
            yield (
                {"deck": "red", "stake": 8, "seed": seed, "won": False, "ante": 1},
                [([[0.0] * 10], 0, [0.4])],
            )

    monkeypatch.setattr(train, "batch", resumed)
    with pytest.raises(InterruptedError):
        train.dataset(job, spec, search.Program())
    rows = train.dataset(job, spec, search.Program())
    assert len(rows) == 2 and calls.count(calls[0]) == 1
    assert len(store.events(job, "selfplay")) == 2


def test_continuation_training_and_fit():
    # All data is generated here. A real checkpoint is never read into this process.
    sp = store.Spec(kind="train", device="cpu", games=2, epochs=1)
    _, choices = evaluate.play((sp, "TRAINFIX", search.Program(), None, True))
    rows = train.validate_rows(choices)
    assert any(len(set(values)) > 1 for _, _, values in rows)
    assert any(xs[0][5] == 0 for xs, _, _ in rows)
    assert all(len(xs) == len(v) and v[i] == max(v) for xs, i, v in rows)
    epoch = next(train.fit(sp, rows, 0, None))
    assert epoch["epoch"] == 1 and epoch["device"] == "cpu"


def test_whole_games_are_reserved_for_validation():
    sp = store.Spec(kind="train", device="cpu", games=2, epochs=1)
    one = [[[0.0] * 10, [0.1] * 10], 1, [0.0, 1.0]]
    other = [[[0.8] * 10, [0.1] * 10], 0, [1.0, 0.0]]
    training, validation = train.grouped_split([one, one, other, other], [[2, 2]])
    assert training == [one, one] and validation == [other, other]
    epoch = next(train.fit(sp, training, 0, None, validation))
    assert 0 <= epoch["validation_accuracy"] <= 1
    with pytest.raises(ValueError):
        train.grouped_split(training, [[0, 3]])


def test_profile_suite_drops_finals_and_never_executes_replies(ledger, monkeypatch):
    from scripts import profile_models
    from tests.test_services import OPTIONS

    request = {
        "model": ollama.MODEL,
        "stream": False,
        "think": False,
        "keep_alive": 0,
        "format": autonomy.Direction.model_json_schema(),
        "options": OPTIONS,
        "messages": [{"role": "user", "content": "A real development fixture"}],
    }
    safe = completed_study("runtime", {"metric": "runtime", "speedup": 1.1})
    store.log(safe, "prompt", request=request, role="planner")
    final = store.submit(store.Spec(kind="final", games=128))
    store.log(final, "prompt", request=request, role="planner")
    with store.db() as c:
        c.execute("update jobs set status='done' where id=?", (final,))
    frozen = profile_models.freeze(40)
    assert len(frozen) == 1 and frozen[0][1] == autonomy.Direction
    monkeypatch.setattr(ollama, "model_digest", lambda *args: "version")
    monkeypatch.setattr(ollama, "complete", lambda *args: "invalid")
    profile_models.run([ollama.MODEL], 40, False)
    assert not store.events(safe, "reply")
