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
                "stage": "comparison",
                "direction": "Improve economy",
                "question": "Do lower costs improve win probability?",
                "rationale": "Failure traces show insufficient scoring options in early shops.",
                "family": "strategy",
                "subtrack": "shop evaluation",
                "hypothesis": "Lower purchase opportunity costs improve build quality.",
                "baseline": "Current universal build-aware shop score.",
                "alternatives": ["Earlier purchases", "Preserve cash longer"],
                "prototype": "Change one bounded shop valuation term.",
                "evaluation": "Paired Endless games with identical development seeds.",
                "success_criteria": "Higher mean terminal ante without transfer losses.",
                "failure_criteria": "No paired gain or lower terminal ante.",
                "resource_budget": "12 games, two workers, one hour maximum.",
                "expected_improvement": "Increase mean terminal ante by at least a quarter ante.",
                "expected_information_gain": "Locate whether purchase timing limits survival.",
                "prior_difference": "Tests purchase timing rather than another utility weight.",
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


def test_technical_replication_is_queued_as_a_prototype(ledger, monkeypatch):
    source = store.submit(store.Spec(kind="prototype", games=8))
    with store.db() as db:
        db.execute("update jobs set status='done' where id=?", (source,))
    proposal = direction(
        stage="replication",
        direction="Replicate the technical study",
        question="Does the measured policy reproduce on fresh seeds?",
        operation="replicate",
        evidence_job=source,
    )
    monkeypatch.setattr(autonomy, "pick", lambda previous: proposal)
    autonomy.control("start")
    autonomy.refill()
    queued, spec = store.claim()
    assert queued != source
    assert spec.kind == "prototype"
    assert store.events(queued, "direction")[0]["payload"]["evidence_job"] == source


def test_planner_keeps_complete_instructions_within_prompt_budget(ledger, monkeypatch):
    monkeypatch.setattr(
        autonomy.library,
        "programme",
        lambda limit: {
            "tracks": {},
            "items": [
                {
                    "id": i,
                    "track": "study " * 20,
                    "question": "question " * 40,
                    "protocol": "planning",
                    "disposition": "revise",
                    "conclusion": "conclusion " * 40,
                    "next": "next " * 40,
                }
                for i in range(limit)
            ],
        },
    )
    monkeypatch.setattr(
        autonomy.library,
        "search",
        lambda *args, **kwargs: [
            {"ref": str(i), "job": i, "category": "source", "text": "evidence " * 100}
            for i in range(5)
        ],
    )
    monkeypatch.setattr(
        autonomy.notebook,
        "research_context",
        lambda **kwargs: [{"title": "note", "description": "memory " * 70} for _ in range(3)],
    )
    monkeypatch.setattr(
        autonomy.records,
        "completed",
        lambda *_args, **_kwargs: [
            {
                "job": deck_index * 8 + stake,
                "objective": objective,
                "deck": deck,
                "stake": stake,
                "n": 8,
                "wins": 4,
                "mean_ante": 3.125,
                "ci95": [0.22, 0.78],
                "regression": False,
            }
            for objective in ("gold", "endless")
            for deck_index, deck in enumerate(autonomy.records.DECKS)
            for stake in range(1, 9)
        ],
    )
    monkeypatch.setattr(
        autonomy.portfolio,
        "snapshot",
        lambda: {
            "families": {
                family: {
                    "planned": 12,
                    "completed": 8,
                    "failed": 2,
                    "measured_positive": 2,
                    "measured_regression": 2,
                    "uncertain": 4,
                    "score": 0.5,
                    "share": 1 / len(autonomy.portfolio.FAMILIES),
                }
                for family in autonomy.portfolio.FAMILIES
            },
            "recommended": "search",
            "history_count": 80,
            "recent": [
                {
                    "job": i,
                    "family": "search",
                    "subtrack": "tree " * 20,
                    "stage": "comparison",
                    "question": "question " * 60,
                    "hypothesis": "hypothesis " * 60,
                    "prior_difference": "prior " * 60,
                    "status": "done",
                    "measured": {
                        "metric": "won",
                        "delta": 0.2,
                        "delta_ci95": [-0.1, 0.4],
                        "adjusted_p": 0.04,
                        "baseline_wins": 1,
                        "candidate_wins": 3,
                        "games": 8,
                        "algorithm": "uct",
                        "search_nodes": 12000,
                        "search_seconds": 4.2,
                    },
                    "interpretation": "interpretation " * 60,
                    "next_hypothesis": "next " * 60,
                    "sources": 3,
                    "failure": "failure " * 60,
                }
                for i in range(3)
            ],
        },
    )

    def capture(_job, prompt, schema, _validate=None):
        assert schema is autonomy.Direction
        assert len(prompt.encode()) <= 23500
        assert "two alternatives, minimal prototype" in prompt
        assert "Research portfolio guidance:" in prompt
        assert prompt.rstrip().endswith(
            "Allow a scientist-proposed family with a concise definition and an explicit reason existing tracks do not cover it. |"
        )
        return direction()

    monkeypatch.setattr(autonomy, "ask", capture)
    assert autonomy.pick({}).question == direction().question


def test_replication_only_reuses_matching_development_evidence(ledger):
    with pytest.raises(ValueError, match="needs an evidence_job"):
        autonomy.validate_direction(
            direction(operation="replicate", stage="replication")
        )
    final = store.submit(store.Spec(kind="final", games=128))
    with store.db() as db:
        db.execute("update jobs set status='done' where id=?", (final,))
    with pytest.raises(ValueError, match="completed development"):
        autonomy.validate_direction(
            direction(operation="replicate", stage="replication", evidence_job=final)
        )


def test_multi_step_search_directions_use_the_planning_study_protocol(ledger):
    with pytest.raises(ValueError, match="operation prototype"):
        autonomy.validate_direction(
            direction(
                family="search",
                subtrack="UCT tree expansion",
                question="Can PUCT guide a sampled future search?",
                operation="compare",
            )
        )


def test_feasibility_evidence_advances_a_planning_comparison(ledger):
    job = store.submit(
        store.Spec(kind="prototype", games=8, deck="painted", stake=4)
    )
    feasibility = direction(
        stage="feasibility",
        family="search",
        subtrack="UCT sampled future feasibility",
        question="Can UCT select a legal first action?",
        operation="prototype",
        games=8,
    )
    store.log(job, "direction", **feasibility.model_dump())
    store.log(job, "study_protocol", split="development", algorithm="uct")
    store.log(job, "study_design", hypothesis=feasibility.hypothesis)
    store.log(
        job,
        "study_result",
        metric="won",
        reviewable=False,
        failed=False,
        baseline={"wins": 0, "n": 8},
        candidate={"wins": 0, "n": 8},
    )
    store.log(
        job,
        "study_game",
        side="candidate",
        seed="D0000001",
        ante=2,
        won=False,
        build=[],
        cash=[],
        actions=[["SelectBlind"]],
    )
    with store.db() as conn:
        conn.execute("update jobs set status='done' where id=?", (job,))

    evidence = autonomy.evidence(job)
    assert evidence["protocol"]["algorithm"] == "uct"
    assert evidence["tapes"][0]["opening"] == [["SelectBlind"]]
    comparison = direction(
        stage="comparison",
        family="search",
        subtrack="UCT rollout policy comparison",
        question="Can a guided UCT rollout improve paired wins?",
        operation="prototype",
        games=32,
        evidence_job=job,
        prior_difference="Uses the verified UCT transition implementation from feasibility.",
    )
    autonomy.validate_direction(comparison)

    replication = direction(
        stage="replication",
        family="search",
        direction="Replicate the UCT feasibility study",
        question="Does the frozen UCT policy reproduce on fresh seeds?",
        operation="replicate",
        games=16,
        objective="gold",
        evidence_job=job,
    )
    autonomy.validate_direction(replication)
    with pytest.raises(ValueError, match="source research family"):
        autonomy.validate_direction(replication.model_copy(update={"family": "runtime"}))

    with pytest.raises(ValueError, match="at most 16"):
        autonomy.validate_direction(
            direction(
                family="search",
                subtrack="UCT tree expansion",
                question="Can PUCT guide a sampled future search?",
                operation="prototype",
                stage="feasibility",
                games=24,
            )
        )

    with pytest.raises(ValueError, match="completed feasibility evidence"):
        autonomy.validate_direction(
            direction(
                family="search",
                subtrack="UCT tree expansion",
                question="Can PUCT guide a sampled future search?",
                operation="prototype",
                stage="comparison",
                games=32,
            )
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
