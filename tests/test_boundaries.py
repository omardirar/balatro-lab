import hashlib
import os
import sqlite3

import httpx
import pytest
from pydantic import ValidationError

from balatro_lab import ollama, store
from balatro_lab.artifacts import publish, read_verified
from balatro_lab.containment import sandbox_command, single
from balatro_lab.evaluate import batch, evaluate
from balatro_lab.protocol import strict_loads
from balatro_lab.scientist import Proposal, Review, history
from balatro_lab.search import Program, Rule


@pytest.fixture
def ledger(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "HOME", tmp_path)
    store.init()
    return tmp_path


@pytest.mark.native
def test_compute_boundary(monkeypatch):
    monkeypatch.setenv("SSH_AUTH_SOCK", "must never propagate")
    info = single("probe", {})
    assert info["uid"] == info["gid"] == 65534
    assert info["simulator"] == 1
    assert info["no_new_privileges"] == "1" and info["seccomp"] == "2"
    assert not int(info["capabilities"], 16)
    assert all(info["denials"].values()), info
    assert not any("nvidia" in d for d in info["devices"])
    assert not set(info["environment"]) & {"SSH_AUTH_SOCK", "DBUS_SESSION_BUS_ADDRESS"}
    for key, ns in (("mount", "mnt"), ("net", "net"), ("pid", "pid")):
        assert info[key + "_ns"] != os.stat("/proc/self/ns/" + ns).st_ino
    with pytest.raises(ValueError):
        sandbox_command("shell", False)


def test_strict_decoding():
    for value in ('{"beam":1,"beam":2}', "NaN", "1e2000", "[Infinity]", "[" * 2000):
        with pytest.raises(ValueError):
            strict_loads(value)
    for text in (
        "ante # instruction",
        "cash\n",
        "ante.attr",
        "0[0]",
        "1+" * 30 + "1",
        "１",
        "max(1, 2, 3)",
    ):
        with pytest.raises(ValidationError):
            Rule(action="joker", when="always", weight=1, formula=text)
    for model, data in (
        (store.Spec, {"workers": True}),
        (Program, {"samples": "2"}),
        (Program, {"rules": [{"action": "joker", "when": "always", "weight": False}]}),
        (Program, {"beam": 7}),
        (
            Proposal,
            {
                "hypothesis": "Observe me",
                "tool": "exec",
                "samples": 1,
                "beam": 1,
                "reserve": 1,
                "rules": [{"action": "joker", "when": "always", "weight": 1}],
            },
        ),
        (
            Review,
            {
                "conclusion": "Some conclusion " * 5,
                "next_hypothesis": "Try a voucher",
                "retain": True,
            },
        ),
    ):
        with pytest.raises(ValidationError):
            model.model_validate(data)


@pytest.mark.parametrize(
    "reply",
    [
        {"content": "x" * 70000},
        {"content": "{}", "tool_calls": [{"name": "shell"}]},
        {"content": []},
    ],
)
def test_malformed_reply(reply):
    with httpx.Client(
        base_url=ollama.ADDRESS,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={"message": reply})
        ),
    ) as client:
        with pytest.raises(ValueError):
            ollama.complete(client, {"model": ollama.MODEL})
        with pytest.raises(ValueError):
            ollama.response(client, "/api/pull")


def test_publication(ledger):
    path = ledger / "model-1-2-3.pt"
    publish(path, b"ok")
    row = {"name": path.name, "epoch": 2, "sha256": hashlib.sha256(b"ok").hexdigest()}
    assert read_verified(ledger, 1, row) == b"ok"
    with pytest.raises(FileExistsError):
        publish(path, b"replace")
    for bad in ({"epoch": 1}, {"name": "../" + path.name}, {"sha256": "no"}):
        with pytest.raises(ValueError):
            read_verified(ledger, 1, {**row, **bad})
    link = ledger / "model-1-2-4.pt"
    link.symlink_to(path)
    with pytest.raises(OSError):
        read_verified(ledger, 1, {**row, "name": link.name})


def test_disallow_forged_memory(ledger):
    for kind, split in (
        ("cycle", "development"),
        ("cycle", "heldout"),
        ("final", "heldout"),
        ("benchmark", "development"),
    ):
        job = store.submit(store.Spec(kind=kind, games=128))
        store.log(job, "protocol", split=split, candidate={}, model=None)
        store.log(job, "results", split=split, retain=True)
        store.log(
            job,
            "finding",
            key="gold/red/8",
            retained=True,
            job_id=job,
            model=None,
            program={},
            results={"retain": True},
        )
        with store.db() as c:
            c.execute("update jobs set status='done' where id=?", (job,))
    assert [r["job_id"] for r in history("gold/red/8", True)] == [1]
    with pytest.raises(sqlite3.IntegrityError), store.db() as c:
        c.execute("update events set payload='{}'")


@pytest.mark.native
def test_replay_and_recovery(ledger):
    spec = store.Spec(games=2, workers=2)
    job = store.submit(spec)
    program = Program(samples=0)
    results = evaluate(job, spec, program, program)
    assert results["better"] == results["worse"] == 0
    assert results == evaluate(job, spec, program, program)
    with pytest.raises(ValueError, match="disagrees"):
        evaluate(job, spec, program, Program())
    assert len(store.events(job, "protocol")) == len(store.events(job, "results")) == 1
    assert len(store.events(job, "game")) == 4


def test_forged_scores_are_rejected(monkeypatch):
    spec = store.Spec()

    def corrupt(op, payload):
        if op == "play":
            yield [{"seed": "TEST", "actions": [["CashOut"]], "won": True}, None]
        else:
            yield {"won": False}

    monkeypatch.setattr("balatro_lab.evaluate.invoke", corrupt)
    with pytest.raises(ValueError, match="replay"):
        list(batch(spec, [(spec, "TEST", Program(), None, False)]))


def test_queue_limit(ledger):
    for _ in range(32):
        store.submit(store.Spec())
    with pytest.raises(ValueError, match="Queue"):
        store.submit(store.Spec())
