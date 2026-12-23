import json
import time

import httpx
import pytest

from backend.routers import console
from balatro_lab import autonomy, live, notebook, records, store, worker
from tests.test_autonomy import direction
from tests.test_gateway import API, browser
from tests.test_notebook import fixture_job


@pytest.fixture(autouse=True)
def ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "HOME", tmp_path)
    store.init()
    notebook.initialize()


def test_status_controls_staleness_and_recovery(monkeypatch):
    monkeypatch.setattr(autonomy, "pick", lambda _: direction())
    autonomy.control("start")
    autonomy.control("start")
    autonomy.refill()
    job, _ = store.claim()
    store.log(job, "protocol", split="development")
    store.log(job, "game", progress=0.25)
    state = live.frame()["state"]
    assert state["experiment"]["progress"] == 0.25
    assert state["phase"] == "experimenting"
    with store.db() as conn:
        conn.execute("update control set heartbeat=?", (time.time() - 60,))
    assert live.frame()["state"]["phase"] == "recovering"
    autonomy.control("pause")
    store.recover()
    store.init()
    assert live.frame()["state"]["mode"] == "paused"
    assert store.claim() is None
    assert autonomy.control("resume")["job"] == job
    assert autonomy.control("stop")["job_status"] == "cancelled"
    assert live.frame()["state"]["experiment"] is None
    assert len(store.events(job, "cancelled")) == 1


async def test_event_cursor_replays_only_development_records():
    first = fixture_job()
    cursor = live.frame()["cursor"]
    fixture_job("final", "heldout", label="SECRET")
    second = fixture_job()
    response = await console.feed(after=0, last_event_id=cursor)
    iterator = response.body_iterator
    message = await anext(iterator)
    await iterator.aclose()
    data = json.loads(message.split("data: ")[1])
    assert "SECRET" not in message
    assert {e["job"] for e in data["activity"]} == {second}
    assert data["state"]["last_success"]["job"] == second
    assert not live.frame(data["cursor"])["activity"]
    assert first != second
    ids = [store.log(None, "research_control", action="pause") for _ in range(70)]
    a = live.frame(data["cursor"])
    b = live.frame(a["cursor"])
    assert [r["id"] for r in a["activity"] + b["activity"]] == ids


def test_gateway_stream_reconnect():
    def upstream(req):
        assert req.headers["last-event-id"] == "42"
        assert "authorization" not in req.headers
        return httpx.Response(
            200,
            content=b"id: 43\ndata: {}\n\n",
            headers={"content-type": "text/event-stream"},
        )

    with browser(upstream) as client:
        response = client.get(
            API + "stream", headers={"last-event-id": "42", "authorization": "private"}
        )
        assert response.text.startswith("id: 43")
        assert "no-store" in response.headers["cache-control"]


def test_matrix_screen_and_pagination():
    job = store.submit(store.Spec(universal=True, deck="blue"))
    store.log(job, "protocol", split="development", model=job, candidate={})
    sample = {
        "n": 4,
        "win_rate": 0,
        "wins": 0,
        "mean_ante": 2,
        "max_ante": 4,
        "mean_score": 100,
        "peak": 80,
        "ci95": [0, 0.49],
    }
    store.log(
        job,
        "results",
        split="development",
        retain=True,
        transfer={"passed": True},
        candidate=sample,
        delta=1,
        regression=False,
        sign_p=0.01,
    )
    store.log(job, "transfer", deck="blue", stake=8, results={"candidate": sample})
    with store.db() as c:
        c.execute("update jobs set status='done' where id=?", (job,))
    latest = fixture_job(wins=1)
    page = records.page(limit=1)
    assert page["before"] == latest
    assert records.page(limit=1, before=latest)["items"][0]["id"] == job
    matrix = records.matrix("adaptive", "gold")
    cell = matrix["cells"][15]
    assert len(matrix["cells"]) == 120 and matrix["incumbent"]["job"] == job
    assert cell["sample"]["win_rate"] == 0.5 and cell["screen"]["win_rate"] == 0
    assert [t["job"] for t in cell["trend"]] == [latest, job]
    assert not records.matrix("qualification", "gold")["cells"][15]["screen"]


def test_linked_revisions_and_reaping(monkeypatch):
    entry = {
        "category": "Open questions",
        "label": "Inference",
        "title": "Study",
        "description": "Observed",
    }
    parent = notebook.annotation(notebook.Annotation(**entry))
    correction = notebook.annotation(notebook.Annotation(**entry, corrects=parent))
    assert [
        r["id"] for r in notebook.entries("memory", thread=correction)["items"]
    ] == [correction, parent]
    children = iter([(9, 0), (10, 0), (0, 0)])
    monkeypatch.setattr(worker.os, "getpid", lambda: 1)
    monkeypatch.setattr(worker.os, "waitpid", lambda *_: next(children))
    worker.reap_sandboxes()
    assert not list(children)


@pytest.mark.native
def test_sandbox_alternate_training_and_diverse_search(tmp_path, monkeypatch):
    from balatro_lab import train
    from balatro_lab.evaluate import batch
    from balatro_lab.scientist import Proposal, novel_plan
    from balatro_lab.search import Program

    monkeypatch.setattr(train, "HOME", tmp_path)
    plan = Proposal(
        tool="train_and_compare",
        hypothesis="Evaluate the ranking loss",
        samples=1,
        beam=2,
        reserve=3,
        architecture="adapters",
        search="diverse",
        training={
            "loss": "ranking",
            "target": "progress",
            "representation": "mechanics",
        },
        rules=[],
    )
    novel_plan(plan, [], Program())
    spec = store.Spec(
        kind="train",
        device="cpu",
        epochs=1,
        games=2,
        workers=1,
        training=plan.training,
        architecture=plan.architecture,
    )
    job = store.submit(spec)
    train.train(job, spec, plan.program())
    assert (
        store.events(job, "model")[0]["payload"]["training"]
        == plan.training.model_dump()
    )
    [(game, _)] = batch(spec, [(spec, "D1111111", plan.program(), job, False)])
    assert game["steps"] > 0


def test_control_error_and_compact_history():
    autonomy.control("stop")
    with pytest.raises(ValueError):
        autonomy.control("resume")
    job = fixture_job()
    summary = records.page(compact=True)["items"][0]
    assert "games" not in summary and "results" not in summary
    assert records.detail(job)["results"]["candidate"]["wins"] == 0
    hidden = fixture_job(kind="final", split="heldout")
    with pytest.raises(ValueError):
        notebook.annotation(
            notebook.Annotation(
                title="Claim",
                description="Conflict",
                label="Inference",
                category="Open questions",
                contradicts=hidden,
            )
        )
