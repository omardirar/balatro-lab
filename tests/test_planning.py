"""The planning adapter must stay on detached player observations."""

import math

import pytest
from jackdaw.engine.actions import Discard, SelectBlind, decode_action, encode_action

from balatro_lab import planning, prototypes
from balatro_lab.arena import Arena


def public_state(seed="PRIVATEFUTURE"):
    arena = Arena("red", 8, seed)
    arena.step(SelectBlind())
    return arena, arena.observe()


def test_planning_worlds_are_deterministic_independent_and_public_only():
    arena, view = public_state()
    before = arena.game.state_hash()
    worlds = planning.sampled_states(view, 8)
    assert arena.game.state_hash() == before
    assert [w.state_hash() for w in worlds] == [
        w.state_hash() for w in planning.sampled_states(view, 8)
    ]
    assert len({w.state_hash() for w in worlds}) == 8
    assert all(w.public_digest == worlds[0].public_digest for w in worlds)
    assert "PRIVATEFUTURE" not in repr(view)
    assert not {"seed", "rng", "rng_state"} & set(view)

    visible = worlds[0].observe()
    assert visible["game"]["ante"] == view["game"]["ante"]
    assert visible["blind"]["chips"] == view["blind"]["chips"]
    assert [c["front"] for c in visible["hand"]] == [c["front"] for c in view["hand"]]


def test_planning_action_transitions_are_legal_and_do_not_mutate_parent():
    arena = Arena("red", 8, "BOUNDARY1")
    view = arena.observe()
    root = planning.PlanningState.from_observation(view)
    before = root.state_hash()
    blind = next(a for a in root.legal_actions() if a[0] == "SelectBlind")
    child = root.apply(blind)
    assert root.state_hash() == before
    assert child.phase() == "selecting_hand"
    assert child.state_hash() != before
    with pytest.raises(ValueError, match="not legal"):
        root.apply(encode_action(Discard((0,))))

    arena.step(SelectBlind())
    hand = planning.PlanningState.from_observation(arena.observe())
    plays = [a for a in hand.legal_actions() if a[0] == "PlayHand"]
    assert len(plays) > 1
    with pytest.raises(planning.ActionSpaceLimit):
        hand.legal_actions(limit=1)
    selected = decode_action(plays[0])
    assert encode_action(selected) == plays[0]
    assert hand.apply(plays[0]).state_hash() != hand.state_hash()


def test_chance_transitions_use_independent_sampled_futures():
    _, view = public_state("NO_ACTUAL_DRAW")
    root = planning.PlanningState.from_observation(view)
    discard = next(
        action
        for action in root.legal_actions()
        if action[0] == "Discard" and len(action[1]) == 5
    )
    outcomes = planning.sampled_transitions(view, discard, 24)
    hands = {
        tuple(card["front"] for card in state.observe()["hand"]) for state in outcomes
    }
    assert len(hands) > 1
    assert len({state.state_hash() for state in outcomes}) == len(outcomes)


def test_observation_boundary_and_value_contract():
    _, view = public_state()
    with pytest.raises(ValueError, match="private-state"):
        planning.PlanningState.from_observation(view | {"rng_state": "secret"})
    with pytest.raises(ValueError, match="private-state"):
        planning.PlanningState.from_observation(view | {"actual_seed": "secret"})
    with pytest.raises(ValueError, match="private-state"):
        planning.PlanningState.from_observation(
            view | {"other": {"future_cards": ["AS"]}}
        )
    with pytest.raises(ValueError, match="private-state"):
        planning.PlanningState.from_observation(
            view | {"private": {"ordered_deck": ["AS"]}}
        )

    state = planning.PlanningState.from_observation(view)
    assert math.isfinite(state.evaluate("gold"))
    assert state.evaluate("gold", lambda observation: observation["game"]["ante"]) == 1
    with pytest.raises(ValueError, match="finite number"):
        state.evaluate("gold", lambda _: float("nan"))
    with pytest.raises(ValueError, match="Scenario index"):
        planning.PlanningState.from_observation(view, 256)


@pytest.mark.parametrize("algorithm", ["uct", "puct", "expectimax", "beam"])
def test_multi_step_search_algorithms_return_host_legal_actions(algorithm):
    arena = Arena("red", 8, "SEARCHSMOKE")
    view = arena.observe()
    root = planning.PlanningState.from_observation(view)
    leaves = []
    result = planning.search(
        view,
        "gold",
        algorithm,
        worlds=2,
        depth=2,
        simulations=4,
        width=2,
        branching=2,
        node_budget=48,
        rollout_steps=1,
        value_function=lambda observation: (
            leaves.append(observation) or observation["game"]["ante"] * 100
        ),
    )
    assert result.action in root.legal_actions()
    assert result.metrics["algorithm"] == algorithm
    assert result.metrics["nodes"] <= 48
    assert result.metrics["worlds"] == 2
    assert result.metrics["seconds"] >= 0
    assert leaves and result.metrics["leaf_evaluations"] > 0


@pytest.mark.parametrize("algorithm", ["expectimax", "beam"])
def test_stochastic_search_covers_each_root_action_with_equal_world_samples(algorithm):
    arena = Arena("red", 8, "BALANCEDROOTS")
    arena.step(SelectBlind())
    view = arena.observe()
    result = planning.search(
        view,
        "gold",
        algorithm,
        worlds=2,
        depth=3,
        simulations=4,
        width=3,
        branching=3,
        node_budget=24,
        rollout_steps=0,
    )

    assert result.metrics["nodes"] == 24
    assert len(result.metrics["root_actions"]) == 3
    assert all(row["samples"] == 2 for row in result.metrics["root_actions"])
    assert all(
        math.isfinite(row["mean_value"]) for row in result.metrics["root_actions"]
    )


def test_mcts_uses_bounded_rollout_policy_on_sampled_observations():
    _, view = public_state("ROLLOUT")
    observed = []

    def rollout(observation, actions, scores):
        observed.append(observation)
        assert len(actions) == len(scores)
        assert "seed" not in observation and "rng" not in observation
        return max(range(len(scores)), key=lambda i: scores[i])

    result = planning.search(
        view,
        "gold",
        "uct",
        worlds=2,
        depth=1,
        simulations=3,
        width=2,
        branching=2,
        node_budget=32,
        rollout_steps=1,
        rollout=rollout,
    )
    assert (
        result.action in planning.PlanningState.from_observation(view).legal_actions()
    )
    assert observed


def test_search_rejects_unknown_objectives_before_expanding_states():
    _, view = public_state("BADOBJECTIVE")
    with pytest.raises(ValueError, match="Unknown planning objective"):
        planning.search(view, "qualification", "uct")


@pytest.mark.parametrize("algorithm", ["uct", "puct"])
def test_tree_search_reuses_only_matching_public_information_states(algorithm):
    arena = Arena("red", 8, "INFORMATIONTREE")
    arena.step(SelectBlind())
    view = arena.observe()
    legal = planning.PlanningState.from_observation(view).legal_actions()
    result = planning.search(
        view,
        "gold",
        algorithm,
        worlds=4,
        depth=4,
        simulations=32,
        width=8,
        branching=4,
        node_budget=128,
        rollout_steps=1,
    )

    assert result.action in legal
    assert result.metrics["nodes"] <= 128
    assert (
        sum(row["visits"] for row in result.metrics["root_actions"])
        == result.metrics["simulations"]
    )
    assert result.metrics["simulations"] > 1


@pytest.mark.native
def test_prototype_cannot_import_planning_or_simulator_internals():
    source = """def decide(*args):
    for name in ('balatro_lab.planning', 'jackdaw.core', 'balatro_lab.evaluate'):
        try:
            __import__(name)
        except ImportError:
            continue
        return False
    return True"""
    with prototypes.machine(source) as call:
        assert call("decide") is True
