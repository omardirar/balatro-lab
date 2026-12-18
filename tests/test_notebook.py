import json
import sqlite3

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from balatro_lab import conversation, notebook, records, store
from balatro_lab.evaluate import compare
from balatro_lab.search import Program


@pytest.fixture
def book(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "HOME", tmp_path)
    store.init()
    notebook.initialize()
    notebook.initialize()


def fixture_job(
    kind="cycle",
    split="development",
    deck="blue",
    objective="gold",
    label="Try a higher reserve",
    wins=0,
):
    spec = store.Spec(
        kind=kind, deck=deck, objective=objective, games=128 if kind == "final" else 2
    )
    job = store.submit(spec)
    loss = {"won": False, "ante": 1, "total": 20, "peak": 20, "build": []}
    win = {**loss, "won": True, "ante": 8}
    result = compare(
        [loss] * spec.games, [win] * wins + [loss] * (spec.games - wins), objective
    )
    store.log(job, "proposal", hypothesis=label)
    store.log(
        job,
        "protocol",
        split=split,
        version="paired-v1",
        model=None,
        base_model=None,
        seeds=["PRIVATE-TEST-SEED"] if split == "heldout" else ["D1", "D2"],
        candidate=Program().model_dump(),
        baseline=Program().model_dump(),
    )
    store.log(job, "results", split=split, **result)
    store.log(
        job,
        "finding",
        retained=False,
        conclusion=label,
        next_hypothesis="Adjust reserve",
    )
    store.log(job, "done", seconds=3)
    with store.db() as c:
        c.execute("update jobs set status='done' where id=?", (job,))
    return job


def test_qualification_does_not_enter_context(book):
    visible = fixture_job()
    final = fixture_job(
        "final", "heldout", "green", label="FORBIDDEN QUALIFICATION", wins=120
    )
    fixture_job("benchmark", "heldout", "plasma", label="PRIVATE BENCHMARK", wins=2)
    fixture_job("cycle", "heldout", "red", label="FORGED HELDOUT", wins=2)
    notebook.maintain()
    notebook.maintain()
    assert [r["job"] for r in notebook.entries("note")["items"]] == [visible]
    assert len(notebook.entries("digest")["items"]) == 1
    assert records.event_page(final)["items"] == []
    assert "seeds" not in records.detail(final)
    for result in [
        conversation.context(),
        notebook.entries("memory"),
        notebook.entries("digest"),
        records.event_page(),
    ]:
        text = json.dumps(result)
        assert all(token not in text for token in ("FORBIDDEN", "PRIVATE", "FORGED"))
    assert records.matrix("qualification", "gold")["measured"] == 1
    assert records.matrix("heldout", "gold")["measured"] == 1
    assert records.matrix("adaptive", "gold")["measured"] == 1
    assert records.matrix("adaptive", "endless")["measured"] == 0


def test_matrix_missing_zero_and_no_pooling(book):
    fixture_job(wins=1)
    latest = fixture_job()
    sample = records.matrix("adaptive", "gold")
    assert len(sample["cells"]) == 120
    done = [x["sample"] for x in sample["cells"] if x["sample"] is not None]
    assert len(done) == 1 and done[0]["job"] == latest and done[0]["win_rate"] == 0
    assert done[0]["ci95"][1] > 0 and done[0]["n"] == 2
    first = records.page(query="reserve", limit=1)
    assert first["items"][0]["id"] == latest
    assert records.page(before=first["before"])["items"][0]["id"] < latest


def test_operator_corrections(book):
    job = fixture_job()
    notebook.maintain()
    prior = notebook.entries("memory")["items"][0]
    entry = {
        "corrects": prior["id"],
        "title": "Correction",
        "description": "Check sample size",
        "category": "Open questions",
        "label": "Inference",
    }
    before = store.events(job)
    notebook.annotation(notebook.Annotation(**entry))
    with pytest.raises(ValidationError):
        notebook.Annotation(**{**entry, "label": "Verified fact"})
    with pytest.raises(sqlite3.IntegrityError), notebook.db(True) as c:
        c.execute("update entries set payload='{}'")
    with pytest.raises(sqlite3.IntegrityError), notebook.db(True) as c:
        c.execute("delete from entries")
    assert store.events(job) == before
    assert "Check sample size" not in str(conversation.context())
    assert (
        notebook.entries("memory", category="Open questions")["items"][0]["job"] == job
    )


def test_chat_and_digest_isolation(book, monkeypatch):
    fixture_job()
    notebook.maintain()
    before = store.events()
    monkeypatch.setattr(conversation.ollama, "model_digest", lambda _: "test")

    def fake(client, body):
        assert "tools" not in body
        return "Untrusted answer"

    monkeypatch.setattr(conversation.ollama, "complete", fake)
    assert conversation.answer("Why was it rejected?")["sources"] == [1]
    assert "Untrusted answer" not in str(conversation.context())
    assert store.events() == before
    notebook.save("settings", {"hours": 1, "enabled": False})
    assert notebook.make_digest() is None
    notebook.make_digest(manual=True)
    assert len(notebook.entries("digest")["items"]) == 2


def test_private_dashboard_routes(book):
    from backend.app import console

    development = fixture_job()
    final = fixture_job(
        "final", "heldout", "green", label="PRIVATE QUALIFICATION", wins=120
    )
    notebook.maintain()
    with TestClient(console, base_url="http://lab") as client:
        assert client.get("/api/lab/overview").status_code == 200
        assert client.get("/api/lab/experiments").json()["items"][0]["id"] == final
        detail = client.get(f"/api/lab/experiments/{final}").json()
        assert "seeds" not in detail
        assert final not in [
            item["job"] for item in notebook.entries("memory")["items"]
        ]
        assert (
            client.get(f"/api/lab/experiments/{development}/events").status_code == 200
        )
        assert (
            client.get("/api/lab/matrix?cohort=qualification").json()["measured"] == 1
        )
        assert (
            client.post(
                "/api/lab/control/jobs",
                json={"kind": "cycle", "games": 2},
                headers={"x-lab-action": "confirm"},
            ).status_code
            == 202
        )
        assert (
            client.post(
                "/api/lab/control/jobs",
                json={"kind": "final", "games": 128},
                headers={"x-lab-action": "confirm"},
            ).status_code
            == 422
        )
        assert client.post("/api/jobs", json={}).status_code == 404
