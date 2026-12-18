import httpx

from balatro_lab import ollama, store
from balatro_lab.formula import compute, parse
from balatro_lab.scientist import Proposal, history
from balatro_lab.worker import refill, schedule


def test_local_validation_repair(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "HOME", tmp_path)
    store.init()
    job = store.submit(store.Spec())
    responses = iter(["seed", "max(0, 1.5 * ante - cash)"])

    def handler(request):
        assert request.url.host == "127.0.0.1" and request.url.port == 11434
        if request.method == "GET":
            return httpx.Response(
                200, json={"models": [{"name": ollama.MODEL, "digest": "test"}]}
            )
        raw = Proposal.model_validate(
            {
                "hypothesis": "test rule",
                "tool": "compare",
                "samples": 1,
                "beam": 1,
                "reserve": 1,
                "rules": [{"action": "joker", "when": "always", "weight": 1}],
            }
        ).model_dump_json()
        return httpx.Response(
            200,
            json={
                "message": {
                    "content": raw.replace(
                        '"formula":"1"', '"formula":"' + next(responses) + '"'
                    )
                }
            },
        )

    client = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: client(transport=httpx.MockTransport(handler), **kwargs),
    )
    plan = ollama.ask(job, "test", Proposal)
    assert compute(parse(plan.rules[0].formula), {"ante": 3, "cash": 2}) == 2.5
    assert len(store.events(job, "reply")) == 2
    assert (
        "Validation errors"
        in store.events(job, "prompt", 1)[0]["payload"]["request"]["messages"][-1][
            "content"
        ]
    )


def test_schedule_and_failed_candidate(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "HOME", tmp_path)
    store.init()
    schedule(store.Spec())
    refill()
    refill()
    job, _spec = store.claim()
    assert store.claim() is None
    store.log(job, "finding", key="gold/red/8", retained=True)
    store.cancel(job)
    assert not history("gold/red/8")
    schedule(None)
    refill()
    assert not store.claim()


def test_avoid_repeating_trials():
    import pytest

    from balatro_lab.scientist import novel_plan
    from balatro_lab.search import Program

    proposal = Proposal(
        hypothesis="Change reserve",
        beam=1,
        samples=2,
        reserve=4,
        tool="compare",
        rules=[{"action": "joker", "when": "always", "weight": 1}],
    )
    novel_plan(proposal, [], Program())
    previous = Program(**proposal.model_dump(exclude={"tool", "hypothesis"}))
    with pytest.raises(ValueError):
        novel_plan(proposal, [{"program": previous.model_dump()}], Program())
