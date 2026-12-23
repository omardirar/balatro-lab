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
    store.log(job, "regression", passed=True)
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


def test_final_draw_is_private_frozen_and_non_repeating(ledger):
    from balatro_lab import evaluate, records

    spec = store.Spec(kind="final", stake=8, games=128)
    a, b = store.submit(spec), store.submit(spec)
    first = evaluate.qualification_seeds(a, spec, "first")
    assert first == evaluate.qualification_seeds(a, spec, "first")
    with pytest.raises(ValueError, match="identity"):
        evaluate.qualification_seeds(a, spec, "changed")
    second = evaluate.qualification_seeds(b, spec, "first")
    assert len(set(first + second + evaluate.seeds("heldout", 128))) == 384
    assert not any(
        row["kind"] == "sealed_block" for row in records.event_page()["items"]
    )
    with store.read() as c:
        assert not list(records.outcomes(c))
    with pytest.raises(ValueError):
        evaluate.qualification_seeds(b, store.Spec(), "first")


def test_incompatible_incumbent_rolls_back_before_planning(ledger, monkeypatch):
    job, spec, _, _ = stage(monkeypatch, "prototype")
    done(job, spec)
    monkeypatch.setattr(lab, "runtime", lambda: "other")
    with store.db() as c:
        assert not incumbent.pending_watch(c)
    assert not incumbent.selected("gold")
    assert store.events(job, "rollback")


def test_activation_requires_regression_proof(ledger, monkeypatch):
    job, spec, _, _ = stage(monkeypatch, "prototype")
    store.log(job, "regression", passed=False)
    done(job, spec)
    assert not incumbent.selected("gold")
    assert store.events(job, "activation")[0]["payload"]["status"] == "unverified"


def test_unique_stage_and_cell_blocks():
    from balatro_lab.context import DECKS

    seen = set()
    for job in (1, 2, 99):
        for stage in (
            "screen",
            "transfer",
            "comparison",
            "confirmation",
            "recheck",
            "canary",
        ):
            for deck in DECKS:
                for stake in range(1, 9):
                    values = lab.block(job, stage, deck, stake, 16)
                    assert len(set(values)) == 16
                    assert not seen.intersection(values)
                    assert all(len(v) == 8 and v.startswith("X") for v in values)
                    seen.update(values)


def test_isolated_parent_survives_both_evaluation_adapters(ledger, monkeypatch):
    from balatro_lab import evaluate, prototypes, records

    active = candidate("prototype", 0)
    called = []

    def row(cfg, seed, win):
        return {
            "seed": seed,
            "deck": cfg.deck,
            "stake": cfg.stake,
            "actions": [["SelectBlind"]],
            "won": win,
            "peak": 12,
            "ante": 8 if win else 1,
            "build": [],
            "total": 500,
            "steps": 1,
            "cash": [],
        }

    def sandbox(cfg, seed, player, scenario):
        called.append((player["id"], seed, scenario))
        return row(cfg, seed, False), 0.1, None

    def verified(spec, items):
        for cfg, seed, *_ in items:
            called.append(("program", seed, cfg.scenario))
            yield row(cfg, seed, True), None

    monkeypatch.setattr(prototypes, "play_isolated", sandbox)
    monkeypatch.setattr(evaluate, "batch", verified)
    job, sp = begin("prototype")
    r = prototypes.agents(job, sp, active["implementation"])
    assert r["candidate"]["wins"] == 0
    assert len(records.detail(job)["games"]) == 2 * sp.games
    store.log(job, "study_result", **r)
    done(job, sp)
    assert lab.research_parent(job, "gold", "agent") == active
    with pytest.raises(ValueError, match="Incompatible"):
        lab.research_parent(job, "gold", "program")
    parent = {
        "job": job,
        "kind": "agent",
        "id": active["id"],
        "program": None,
        "model": None,
    }
    job, sp = begin("cycle")
    with store.db() as c:
        store.record(c, job, "incumbent", parent)
    called.clear()
    r = evaluate.evaluate(job, sp, Program(), Program(reserve=4))
    assert r["candidate"]["wins"] == 8 and r["baseline"]["wins"] == 0
    assert all(k == active["id"] for k, *_ in called[:8])
    assert [v[1:] for v in called[:8]] == [v[1:] for v in called[8:]]
    assert records.detail(job)["protocol"]["baseline_kind"] == "agent"


def test_bounded_continuations_do_not_spend_retry_budget(ledger):
    job, sp = begin("cycle")
    for i in range(5):
        with store.db() as c:
            assert not worker.continue_stage(c, job)
            store.record(c, job, "validation_game", {"checkpoint": i})
            assert worker.continue_stage(c, job)
        assert store.claim()[0] == job
    store.log(job, "validation_game", checkpoint=6)
    with store.db() as c:
        assert not worker.continue_stage(c, job)
    store.recover()
    with store.db() as c:
        c.execute("update jobs set due=0")
    assert store.claim()[0] == job
    store.recover()
    with store.read() as c:
        assert autonomy.session(c)["failures"] == 1
    assert len(store.events(job, "retry")) == sp.retries


def test_transfer_mixed_losses_are_rechecked_and_held(ledger, monkeypatch):
    job, sp = begin("cycle")
    base = lab.builtin("gold")
    trial = candidate("cycle", 0)
    pair = {"id": "ab", "baseline": base, "candidate": trial}
    synthetic(monkeypatch, trial["id"])
    orig = lab.play_side

    def uncertain(spec, player, items, scenarios):
        for r, sec, s in orig(spec, player, items, scenarios):
            # Balanced gains and losses in one non-Gold cell.
            if r["deck"] == "red" and r["stake"] == 1:
                r["won"] = r["won"] ^ (int(r["seed"], 36) % 2 == 0)
            yield r, sec, s

    monkeypatch.setattr(lab, "play_side", uncertain)
    result = lab.transfer(job, sp, pair, {"transfer": 4, "recheck": 16, "margin": 0.1})
    assert result["rechecked"] == 16 and len(result["gold_by_deck"]) == 15
    assert result["unresolved_cells"][0][:2] == ["red", 1]
    assert not result["passed"]


def test_forecast_cannot_override_confirmation():
    pilot = {
        "metric": "won",
        "better": 32,
        "worse": 0,
        "candidate": {"n": 32},
        "timing": {"baseline": 2, "candidate": 3},
    }
    plan = {"confirmation": 128, "minimum": 0.02}
    assert lab.forecast(pilot, plan, {"alpha": 0.025})["estimated_pass"] == 1
    result = lab.forecast(pilot | {"better": 0}, plan, {"alpha": 0.025})
    assert result["estimated_pass"] == 0 and result["arm_seconds"] == 640


def test_trial_audit_rejects_wrong_ledger_and_final_records(ledger):
    from balatro_lab import acceptance

    with pytest.raises(RuntimeError, match="separate"):
        acceptance.require_probe()
    store.submit(store.Spec(kind="final", games=128))
    with store.read() as c, pytest.raises(RuntimeError, match="qualification"):
        acceptance.audit(c)


def test_monitoring_fixed_reference_is_nonadaptive(ledger, monkeypatch):
    from balatro_lab import acceptance, records

    job, sp, trial, _ = stage(monkeypatch, "prototype")
    done(job, sp)
    autonomy.refill()
    check, cfg = store.claim()
    watch = store.events(check, "watch")[0]["payload"]
    lab.monitor(check, cfg, watch)
    done(check, cfg)
    assert incumbent.selected("gold")["id"] == trial["id"]
    assert len(store.events(check, "reference_game")) == 30
    with store.read() as c:
        assert acceptance.audit(c) == 1
        assert [r["job"] for r in records.outcomes(c)] == [job]
        series = records.reference_history(c)
    assert series["gold"][0]["n"] == 15 and not series["endless"]
    assert series["gold"][0]["job"] == job
    with pytest.raises(ValueError):
        autonomy.evidence(check)


def test_discretionary_mix_cannot_consume_sealed_results(ledger):
    from balatro_lab import portfolio

    job = store.submit(store.Spec())
    store.log(job, "usage", allocation={"discovery": 3600})
    final = store.submit(store.Spec(kind="final", games=128))
    store.log(final, "usage", allocation={"diagnostics": 9000})
    assert portfolio.snapshot()["wall_time"]["next_discretionary"] == "diagnostics"
