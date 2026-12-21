"""Portable integration tests. Synthetic results stop at the verified game boundary."""

import json

import pytest
from jackdaw.engine.actions import SelectBlind

from balatro_lab import autonomy, incumbent, planning, store, worker
from balatro_lab import competition as lab
from balatro_lab.arena import Arena
from balatro_lab.search import Program


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "HOME", tmp_path)
    store.init()
    autonomy.control("start")


def begin(kind):
    spec = store.Spec(kind=kind, universal=True, games=8)
    job = store.submit(spec)
    store.log(
        job,
        "direction",
        stage="feasibility",
        operation="prototype" if kind == "prototype" else "compare",
        family="strategy",
    )
    with store.db() as db:
        db.execute("update research_session set job=?", (job,))
    assert store.claim()[0] == job
    return job, spec


def done(job, spec):
    with store.db() as db:
        db.execute("update jobs set status='done' where id=?", (job,))
        incumbent.finish(db, job, spec)
        incumbent.finish(db, job, spec)
        store.record(db, job, "done", {"seconds": 1})


def synthetic(monkeypatch, champion, mode="wins"):
    counts = []

    def side(spec, player, items, scenarios):
        for cfg, seed in items:
            counts.append((player["id"], seed))
            winner = player["id"] == champion
            if mode == "ties" and len(scenarios) > 128:
                winner = False
            if mode == "failed_confirmation" and len(scenarios) == 128:
                winner = False
            if mode == "rollback":
                winner = not winner
            yield (
                {
                    "won": winner,
                    "seed": seed,
                    "deck": cfg.deck,
                    "stake": cfg.stake,
                    "ante": 8 if winner else 1,
                    "build": [],
                    "cash": [],
                    "total": 10,
                    "peak": 5,
                    "steps": 1,
                    "actions": [["PlayHand", [int(winner)]]],
                },
                0.5,
                None,
            )

    monkeypatch.setattr(lab, "play_side", side)
    return counts


def candidate(kind, version):
    if kind == "prototype":
        return lab.isolated("gold", {"source": f"def decide(*args): return {version}"})
    return lab.builtin("gold", Program(reserve=4 + version))


def stage(monkeypatch, kind, version=0, mode="wins"):
    job, spec = begin(kind)
    parent = lab.pinned(job, "gold")
    base = lab.resolve(parent, "gold")
    trial = candidate(kind, version)
    calls = synthetic(monkeypatch, trial["id"], mode)
    r = lab.contest(job, spec, base, trial)
    store.log(
        job,
        "study_result" if kind == "prototype" else "results",
        split="development",
        **r,
    )
    assert incumbent.selected("gold") == parent
    decision = lab.advance(job, spec, r)
    before = len(calls)
    assert lab.advance(job, spec, r) == decision
    assert len(calls) == before
    assert incumbent.selected("gold") == parent
    return job, spec, trial, decision


@pytest.mark.parametrize("kind", ["cycle", "prototype"])
def test_full_gate_restart_canary_and_rollback(ledger, monkeypatch, kind):
    job, spec, trial, gate = stage(monkeypatch, kind)
    assert gate["eligible"]
    done(job, spec)
    active = incumbent.selected("gold")
    assert active["id"] == trial["id"]
    assert lab.resolve(active, "gold") == trial
    assert len(store.events(job, "promotion")) == 1
    assert store.events(job, "gate_transfer")[0]["payload"]["configurations"] == 120
    stages = {}
    for e in store.events(job, limit=5000):
        r = e["payload"]
        if (
            e["kind"] in ("game", "study_game", "validation_game")
            and r["side"] == "candidate"
        ):
            stages.setdefault(r["stage"], []).append(r["seed"])
    unique = [s for seeds in stages.values() for s in seeds]
    assert len(unique) == len(set(unique))
    # No new model prompt until monitoring finishes, even after reopening the DB.
    store.init()
    autonomy.refill()
    check, cfg = store.claim()
    watch = store.events(check, "watch", 1)[0]["payload"]
    synthetic(monkeypatch, trial["id"], "rollback")
    lab.monitor(check, cfg, watch)
    done(check, cfg)
    assert not incumbent.selected("gold")
    assert store.events(job, "rollback")


@pytest.mark.parametrize(
    "kind,second",
    [("prototype", "cycle"), ("cycle", "prototype"), ("prototype", "prototype")],
)
def test_cross_runner_parent_and_stale_activation(ledger, monkeypatch, kind, second):
    first, sp, _, _ = stage(monkeypatch, kind)
    done(first, sp)
    job, spec, _, _ = stage(monkeypatch, second, 1)
    assert store.events(job, "incumbent")[0]["payload"]["job"] == first
    incumbent.withdraw(first)
    done(job, spec)
    assert store.events(job, "activation")[0]["payload"]["status"] == "stale parent"
    assert not incumbent.selected("gold")


@pytest.mark.parametrize("mode", ["ties", "failed_confirmation"])
def test_inconclusive_gate_never_activates(ledger, monkeypatch, mode):
    job, spec, _, gate = stage(monkeypatch, "prototype", mode=mode)
    assert not gate["eligible"]
    done(job, spec)
    assert not incumbent.selected("gold")


def test_observation_switch(ledger, monkeypatch):
    store.log(None, "promotion_mode", enabled=False)
    job, spec, _, gate = stage(monkeypatch, "cycle")
    assert gate["eligible"]
    done(job, spec)
    assert not incumbent.selected("gold")
    assert store.events(job, "activation")[0]["payload"]["status"] == "observation only"


def test_interrupted_match_reuses_verified_rows_for_exact_attempt(ledger, monkeypatch):
    job, spec = begin("prototype")
    trial = candidate("prototype", 0)
    base = lab.builtin("gold")
    calls = synthetic(monkeypatch, trial["id"])
    original = lab.play_side

    def interrupt(*args):
        for i, row in enumerate(original(*args)):
            if i == 2:
                raise InterruptedError
            yield row

    with monkeypatch.context() as m:
        m.setattr(lab, "play_side", interrupt)
        with pytest.raises(InterruptedError):
            lab.contest(job, spec, base, trial)
    assert len(store.events(job, "study_game")) == 2
    calls.clear()
    lab.contest(job, spec, base, trial)
    assert len(calls) == 14
    lab.contest(job, spec, base, trial, attempt=1)
    assert len(calls) == 30
    bad = json.loads(json.dumps(trial))
    bad["implementation"]["source"] = "different"
    with pytest.raises(ValueError, match="identity"):
        lab.validate(bad, "gold")


def test_recovery_stops_repeating_and_stop_clears_legacy(ledger, monkeypatch):
    def unavailable(state):
        raise ValueError("Offline")

    monkeypatch.setattr(autonomy, "pick", unavailable)
    for _ in range(5):
        autonomy.refill()
        with store.db() as db:
            db.execute("update research_session set retry_at=0")
    with store.read() as db:
        assert autonomy.session(db)["mode"] == "paused"
    assert len(store.events(kind="research_failure")) == 3
    autonomy.control("stop")
    worker.schedule(store.Spec())
    autonomy.control("stop")
    worker.refill()
    assert store.claim() is None


@pytest.mark.parametrize("algorithm", ["uct", "puct", "beam", "expectimax"])
def test_fresh_arena_common_scenarios(algorithm):
    def run():
        a = Arena("red", 8, "SEARCHSM")
        a.step(SelectBlind())
        v = a.observe()
        r = planning.search(
            v,
            "gold",
            algorithm,
            worlds=2,
            depth=2,
            simulations=6,
            branching=2,
            width=2,
            node_budget=16,
        )
        assert r.metrics["root_moves_visited"] <= 2
        return (planning.PlanningState.from_observation(v).state_hash(), r.action)

    assert run() == run()
