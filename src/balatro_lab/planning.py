"""Bounded planning states reconstructed only from player-visible observations.

This module is for the trusted host. Prototype code is never given a ``Game`` object,
the sampled seed, or access to this module through its sandbox.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from itertools import combinations
from typing import Any, Literal

from jackdaw.core import Game, Legality
from jackdaw.engine.actions import (
    Discard,
    GamePhase,
    PlayHand,
    UseConsumable,
    decode_action,
    encode_action,
)
from jackdaw.env.consumable_targets import (
    get_consumable_target_spec,
    get_valid_target_cards,
)

OBJECTIVE = Literal["gold", "endless"]
ALGORITHM = Literal["uct", "puct", "expectimax", "beam"]
_SEED_DOMAIN = b"balatro-lab/player-view-planning/v2\0"
_SEED_ALPHABET = "123456789ABCDEFGHIJKLMNPQRSTUVWXYZ"
_PLAYER_KEY = 0x504C414E4E494E47  # A fixed planning-only pseudonymization key.
_MAX_VIEW_BYTES = 2 << 20
_MAX_SCENARIOS = 256
_MAX_ACTIONS = 8192
_FORBIDDEN_FIELDS = {
    "actual_seed",
    "game_seed",
    "hidden_seed",
    "seed",
    "rng",
    "rng_state",
    "game_rng",
    "random_state",
    "draw_order",
    "shuffle_order",
    "deck_order",
    "ordered_deck",
    "future_deck",
    "future_cards",
    "actual_state",
    "private_state",
    "true_state",
}


class ActionSpaceLimit(ValueError):
    """The visible state has more actions than the caller's explicit budget."""


def _public_document(view: Mapping[str, Any]) -> tuple[dict[str, Any], bytes]:
    if not isinstance(view, Mapping):
        raise TypeError("Planning requires a player-visible mapping")
    try:
        raw = json.dumps(
            dict(view), allow_nan=False, sort_keys=True, separators=(",", ":")
        ).encode()
    except (TypeError, ValueError) as exc:
        raise ValueError("Observation is not bounded finite JSON") from exc
    if len(raw) > _MAX_VIEW_BYTES:
        raise ValueError("Observation exceeds planning input limit")
    document = json.loads(raw)
    stack = [document]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            for key, value in current.items():
                normalized = str(key).casefold().replace("-", "_")
                if normalized in _FORBIDDEN_FIELDS or any(
                    marker in normalized
                    for marker in (
                        "seed",
                        "rng",
                        "random_state",
                        "draw_order",
                        "shuffle_order",
                    )
                ):
                    raise ValueError("Observation contains a private-state field")
                stack.append(value)
        elif isinstance(current, list):
            stack.extend(current)
    # Keys are ephemeral presentation tokens. Preserve public order and aliases.
    document = canonical_view(document)
    return document, json.dumps(
        document, sort_keys=True, separators=(",", ":")
    ).encode()


def canonical_view(view):
    identities = {}

    def visit(value):
        if isinstance(value, list):
            return [visit(item) for item in value]
        if isinstance(value, dict):
            return {
                k: identities.setdefault(item, len(identities) + 1)
                if k == "id" and type(item) is int
                else visit(item)
                for k, item in sorted(value.items())
            }
        return value

    return visit(view)


def _hypothetical_seed(public_bytes: bytes, scenario: int) -> str:
    """Derive a reproducible, domain-separated seed from public data only."""
    if type(scenario) is not int or not 0 <= scenario < _MAX_SCENARIOS:
        raise ValueError("Scenario index is outside the planning budget")
    digest = hashlib.sha256(
        _SEED_DOMAIN + scenario.to_bytes(2, "big") + public_bytes
    ).digest()
    return "".join(_SEED_ALPHABET[b % len(_SEED_ALPHABET)] for b in digest[:8])


class PlanningState:
    """An independent sampled state, never a wrapper around the actual game."""

    __slots__ = ("__game", "public_digest", "scenario")

    def __init__(self, game: Game, scenario: int, public_digest: str):
        self.__game = game
        self.scenario = scenario
        self.public_digest = public_digest

    @classmethod
    def from_observation(
        cls, view: Mapping[str, Any], scenario: int = 0, scenario_block: str = ""
    ):
        document, raw = _public_document(view)
        if not isinstance(scenario_block, str) or len(scenario_block) > 64:
            raise ValueError("Invalid scenario block")
        seed = _hypothetical_seed(scenario_block.encode() + b"/" + raw, scenario)
        game = Game.from_player_view(document, seed=seed)
        return cls(game, scenario, hashlib.sha256(raw).hexdigest())

    def clone(self) -> PlanningState:
        """Clone this sampled world, preserving its hypothetical future stream."""
        return PlanningState(self.__game.clone(), self.scenario, self.public_digest)

    def observe(self) -> dict[str, Any]:
        """Return a detached player view of this sampled state."""
        return self.__game.player_view(_PLAYER_KEY)

    def phase(self) -> str:
        return self.__game.phase.value

    def state_hash(self) -> str:
        """Hash a sampled state for trusted transposition tables."""
        return self.__game.state_hash()

    def terminal(self, objective: OBJECTIVE) -> bool:
        return self.__game.phase == GamePhase.GAME_OVER or (
            objective == "gold" and self.__game.won
        )

    def legal_actions(self, *, limit: int = _MAX_ACTIONS) -> list[list[Any]]:
        """Enumerate legal actions, including hand subsets and consumable targets."""
        if type(limit) is not int or not 1 <= limit <= _MAX_ACTIONS:
            raise ValueError("Invalid legal-action budget")
        game = self.__game
        candidates = []
        for action in game.legal_actions(Legality.BALATROBOT):
            if isinstance(action, PlayHand):
                hand_size = len(game.hand)
                forced = {
                    i
                    for i, card in enumerate(game.hand)
                    if card.ability.get("forced_selection")
                }
                candidates.extend(
                    PlayHand(p)
                    for n in range(1, min(5, hand_size) + 1)
                    for p in combinations(range(hand_size), n)
                    if forced.issubset(p)
                )
            elif isinstance(action, Discard):
                hand_size = len(game.hand)
                candidates.extend(
                    Discard(p)
                    for n in range(1, min(5, hand_size) + 1)
                    for p in combinations(range(hand_size), n)
                )
            elif isinstance(action, UseConsumable):
                card = game.consumables[action.card_index]
                spec = get_consumable_target_spec(card)
                if spec.needs_card_targets:
                    valid = get_valid_target_cards(card, game.hand)
                    candidates.extend(
                        UseConsumable(action.card_index, p)
                        for n in range(spec.min_targets, min(spec.max_targets, 5) + 1)
                        for p in combinations(valid, n)
                    )
                else:
                    candidates.append(action)
            else:
                candidates.append(action)
            if len(candidates) > limit:
                raise ActionSpaceLimit("Legal-action budget exceeded")
        legal = [action for action in candidates if game.check(action) is None]
        encoded = [encode_action(action) for action in legal]
        if not encoded:
            raise RuntimeError("Simulator returned no legal player action")
        return encoded

    def apply(self, action: list[Any] | tuple[Any, ...]) -> PlanningState:
        """Apply a legal encoded action to a clone; leave this state unchanged."""
        game = self.__game
        try:
            decoded = decode_action(action)
        except (TypeError, ValueError, KeyError, IndexError) as exc:
            raise ValueError("Invalid planning action") from exc
        if game.check(decoded) is not None:
            raise ValueError("Planning action is not legal in this state")
        child = game.clone()
        child.step(decoded)
        return PlanningState(child, self.scenario, self.public_digest)

    def evaluate(
        self,
        objective: OBJECTIVE,
        value_function: Callable[[dict[str, Any]], float] | None = None,
    ) -> float:
        """Evaluate terminal outcome or a public-state leaf estimate.

        The default non-terminal value is a diagnostic baseline, not a trained value
        model. Search studies should supply and compare their own bounded evaluator.
        """
        if objective not in ("gold", "endless"):
            raise ValueError("Unknown planning objective")
        game = self.__game
        if self.terminal(objective):
            if objective == "gold":
                return float(game.won)
            return min(1.0, game.ante / 32)
        if value_function is not None:
            value = value_function(self.observe())
            if (
                type(value) not in (int, float)
                or not math.isfinite(value)
                or abs(value) > 1_000_000
            ):
                raise ValueError("Value function must return one bounded finite number")
            return min(1.0, max(0.0, float(value)))
        target = max(1, int(game.blind.chips))
        progress = min(1.0, max(0.0, game.chips / target))
        raw = float(
            100 * game.ante
            + 25 * progress
            + min(20, max(0, game.dollars))
            + 2 * len(game.jokers)
            + max(0, game.hands_left)
        )
        return min(0.999, raw / (1000 if objective == "gold" else 3200))


def sampled_states(
    view: Mapping[str, Any], count: int, scenario_block=""
) -> list[PlanningState]:
    """Create common reproducible hypothetical worlds from one public observation."""
    if type(count) is not int or not 1 <= count <= _MAX_SCENARIOS:
        raise ValueError("Invalid sampled-world budget")
    return [
        PlanningState.from_observation(view, i, scenario_block) for i in range(count)
    ]


def sampled_transitions(
    view: Mapping[str, Any], action: list[Any] | tuple[Any, ...], count: int
) -> list[PlanningState]:
    """Apply one action in independently sampled worlds for chance-node estimates."""
    return [state.apply(action) for state in sampled_states(view, count)]


@dataclass(frozen=True)
class SearchResult:
    action: list[Any]
    metrics: dict[str, Any]


def _ranked_actions(state: PlanningState, objective: OBJECTIVE):
    """Return legal actions in bounded-search order and low preview/action scores."""
    from .context import Context
    from .search import Program, discards, purchase

    game = state._PlanningState__game
    view = state.observe()
    actions = state.legal_actions()
    decoded = [decode_action(action) for action in actions]
    scores = []
    play_scores = {}
    for i, action in enumerate(decoded):
        score = 0.0
        if isinstance(action, PlayHand):
            score = float(game.preview_play(action.card_indices, rolls="low").total)
            play_scores[i] = score
        elif game.phase.value == "shop":
            score = float(
                purchase(
                    game, action, Program(), Context.from_view(view, objective), view
                )
            )
        scores.append(score)

    priority = [0.0] * len(actions)
    for i, score in play_scores.items():
        priority[i] = score
    if game.phase.value == "blind_select":
        for i, action in enumerate(decoded):
            if action.__class__.__name__ == "SelectBlind":
                priority[i] = 1_000_000.0
    elif game.phase.value == "round_eval":
        for i, action in enumerate(decoded):
            if action.__class__.__name__ == "CashOut":
                priority[i] = 1_000_000.0
    elif game.phase.value == "shop":
        priority = scores.copy()
    elif game.phase.value == "selecting_hand":
        best = max(play_scores.values(), default=0.0)
        target = max(1.0, float(game.blind.chips - game.chips))
        if game.discards_left and best < target:
            suggestions = {
                tuple(encode_action(action)[1]): encode_action(action)
                for action in discards(game)
            }
            by_encoded = {
                json.dumps(a, separators=(",", ":")): i for i, a in enumerate(actions)
            }
            bonus = max(1.0, min(target - best, target * 0.1))
            for action in suggestions.values():
                index = by_encoded.get(json.dumps(action, separators=(",", ":")))
                if index is not None:
                    priority[index] = best + bonus

    # Stable descending order. Existing action order breaks equal-priority ties.
    order = sorted(range(len(actions)), key=lambda i: (-priority[i], i))
    return (
        [actions[i] for i in order],
        [scores[i] for i in order],
        [priority[i] for i in order],
    )


def _validate_budget(
    algorithm: ALGORITHM,
    worlds: int,
    depth: int,
    simulations: int,
    width: int,
    branching: int,
    node_budget: int,
    rollout_steps: int,
    exploration: float,
    widening: float,
    alpha: float,
):
    if algorithm not in ("uct", "puct", "expectimax", "beam"):
        raise ValueError("Unsupported planning algorithm")
    bounds = (
        (worlds, 1, 16),
        (depth, 1, 6),
        (simulations, 1, 128),
        (width, 1, 32),
        (branching, 1, 16),
        (node_budget, 1, 2048),
        (rollout_steps, 0, 6),
    )
    if any(
        type(value) is not int or not low <= value <= high
        for value, low, high in bounds
    ):
        raise ValueError("Search budget is outside host limits")
    if algorithm == "beam" and width < branching:
        raise ValueError("Beam width must cover the root branching budget")
    if algorithm in ("uct", "puct") and node_budget < simulations:
        raise ValueError("Node budget must cover the simulation budget")
    if algorithm in ("expectimax", "beam") and node_budget < worlds * branching:
        raise ValueError("Node budget must cover root branches across sampled worlds")
    for value in (exploration, widening, alpha):
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("Search constants must be finite numbers")
    if (
        not 0 <= exploration <= 20
        or not 0.1 <= widening <= 8
        or not 0.1 <= alpha <= 0.9
    ):
        raise ValueError("Search constants are outside host limits")


def search(
    view: Mapping[str, Any],
    objective: OBJECTIVE,
    algorithm: ALGORITHM,
    *,
    worlds: int = 4,
    depth: int = 3,
    simulations: int = 16,
    width: int = 8,
    branching: int = 4,
    node_budget: int = 256,
    rollout_steps: int = 2,
    exploration: float = 2.0,
    widening: float = 1.5,
    alpha: float = 0.5,
    scenario_block: str = "",
    rollout: Callable[[dict[str, Any], list[list[Any]], list[float]], int]
    | None = None,
    value_function: Callable[[dict[str, Any]], float] | None = None,
) -> SearchResult:
    """Choose a legal root action with sampled multi-step planning.

    UCT/PUCT use progressive widening over priority-ordered actions. Expectimax
    averages outcomes over independent determinizations and maximizes at player
    decisions. Beam search retains a bounded set of distinct sampled states.
    """
    import time

    if objective not in ("gold", "endless"):
        raise ValueError("Unknown planning objective")
    _validate_budget(
        algorithm,
        worlds,
        depth,
        simulations,
        width,
        branching,
        node_budget,
        rollout_steps,
        exploration,
        widening,
        alpha,
    )
    started = time.perf_counter()
    roots = sampled_states(view, worlds, scenario_block)
    root_actions, _root_scores, root_priorities = _ranked_actions(roots[0], objective)
    root_count = min(branching, len(root_actions))
    node_count = 0
    leaf_evaluations = 0
    value_cache_hits = 0
    value_cache = {}

    def observation_key(state):
        observation = state.observe()
        encoded = json.dumps(
            observation, sort_keys=True, separators=(",", ":")
        ).encode()
        return hashlib.sha256(encoded).digest()

    def value(state):
        nonlocal leaf_evaluations, value_cache_hits
        if state.terminal(objective):
            return state.evaluate(objective)
        observation = state.observe()
        key = observation_key(state)
        if key in value_cache:
            value_cache_hits += 1
            return value_cache[key]
        leaf_evaluations += 1
        result = state.evaluate(
            objective,
            (lambda _view: value_function(observation)) if value_function else None,
        )
        value_cache[key] = result
        return result

    def choose_rollout(state, actions, scores):
        if rollout is None:
            return max(range(len(actions)), key=lambda i: (scores[i], -i))
        choice = rollout(state.observe(), actions, scores)
        if type(choice) is not int or not 0 <= choice < len(actions):
            raise ValueError("Rollout policy returned an invalid action index")
        return choice

    def rollout_value(state, budget=None):
        nonlocal node_count
        for _ in range(rollout_steps):
            if (
                state.terminal(objective)
                or (budget is not None and budget[0] <= 0)
                or (budget is None and node_count >= node_budget)
            ):
                break
            actions, scores, _ = _ranked_actions(state, objective)
            state = state.apply(actions[choose_rollout(state, actions, scores)])
            node_count += 1
            if budget is not None:
                budget[0] -= 1
        return value(state)

    if algorithm in ("uct", "puct"):

        class Node:
            __slots__ = (
                "actions",
                "children",
                "edge_total",
                "edge_visits",
                "priorities",
                "priors",
                "scores",
                "visits",
            )

            def __init__(self):
                self.visits = 0
                self.actions = None
                self.scores = None
                self.priorities = None
                self.priors = None
                self.edge_total = []
                self.edge_visits = []
                self.children = {}

        node_table = {}
        for simulation in range(simulations):
            state = roots[simulation % worlds].clone()
            root_key = observation_key(state)
            root = node_table.setdefault(root_key, Node())
            node = root
            path_nodes = [node]
            path_edges = []
            for _ in range(depth):
                if state.terminal(objective):
                    break
                if node.actions is None:
                    node.actions, node.scores, node.priorities = _ranked_actions(
                        state, objective
                    )
                    exps = [
                        math.exp(
                            max(
                                -60.0,
                                min(
                                    60.0,
                                    (priority - node.priorities[0])
                                    / max(1.0, abs(node.priorities[0]))
                                    * 4,
                                ),
                            )
                        )
                        for priority in node.priorities
                    ]
                    total = sum(exps)
                    node.priors = [x / total for x in exps]
                    node.edge_total = [0.0] * len(node.actions)
                    node.edge_visits = [0] * len(node.actions)
                allowed = min(
                    len(node.actions),
                    branching,
                    max(1, math.ceil(widening * ((node.visits + 1) ** alpha))),
                )
                unvisited = next(
                    (i for i in range(allowed) if node.edge_visits[i] == 0), None
                )
                if unvisited is not None:
                    choice = unvisited
                else:
                    log_parent = math.log(max(1, node.visits))

                    def uct(i, node=node, log_parent=log_parent):
                        visits = node.edge_visits[i]
                        mean = node.edge_total[i] / visits if visits else 0.0
                        if algorithm == "puct":
                            bonus = (
                                exploration
                                * node.priors[i]
                                * math.sqrt(node.visits + 1)
                                / (1 + visits)
                            )
                        else:
                            bonus = (
                                exploration * math.sqrt(log_parent / visits)
                                if visits
                                else float("inf")
                            )
                        return mean + bonus, node.priorities[i], -i

                    choice = max(range(allowed), key=uct)
                state = state.apply(node.actions[choice])
                node_count += 1
                path_edges.append((node, choice))
                child_key = observation_key(state)
                child = node_table.get(child_key)
                is_new_state = child is None
                if is_new_state:
                    child = Node()
                    node_table[child_key] = child
                node.children.setdefault(choice, {})[child_key] = child
                node = child
                path_nodes.append(node)
                if node_count >= node_budget or is_new_state:
                    break
            outcome = rollout_value(state)
            for item in path_nodes:
                item.visits += 1
            for parent, choice in path_edges:
                parent.edge_visits[choice] += 1
                parent.edge_total[choice] += outcome
            if node_count >= node_budget:
                break
        root = node_table[observation_key(roots[0])]
        if not any(root.edge_visits):
            raise RuntimeError("MCTS exhausted its node budget before expansion")
        best = max(
            range(len(root.actions)),
            key=lambda i: (
                root.edge_visits[i],
                root.edge_total[i] / root.edge_visits[i]
                if root.edge_visits[i]
                else float("-inf"),
                root.priorities[i],
                -i,
            ),
        )
        details = [
            {
                "action": root.actions[i],
                "visits": root.edge_visits[i],
                "mean_value": root.edge_total[i] / root.edge_visits[i]
                if root.edge_visits[i]
                else None,
                "prior": root.priors[i],
            }
            for i in range(len(root.actions))
        ]
        simulations_done = sum(root.edge_visits)
    elif algorithm == "expectimax":
        root_values = [[] for _ in range(root_count)]

        def maximize(states, remaining, allowance):
            # An action is chosen jointly for indistinguishable observations. Only
            # newly visible information may split the next decision.
            nonlocal node_count
            groups = {}
            values = {}
            for i, state in enumerate(states):
                if state.terminal(objective) or allowance <= 0:
                    values[i] = value(state)
                elif remaining <= 0:
                    values[i] = rollout_value(state, [allowance])
                else:
                    groups.setdefault(observation_key(state), []).append(i)
            for indices in groups.values():
                moves = _ranked_actions(states[indices[0]], objective)[0][
                    : min(branching, allowance)
                ]
                child_allowance = (allowance - len(moves)) // len(moves)
                best_values = None
                for action in moves:
                    children = [states[i].apply(action) for i in indices]
                    node_count += len(children)
                    scores = maximize(children, remaining - 1, child_allowance)
                    if best_values is None or sum(scores) > sum(best_values):
                        best_values = scores
                values.update(zip(indices, best_values, strict=True))
            return [values[i] for i in range(len(states))]

        per_root_world = node_budget // (root_count * worlds)
        for index, action in enumerate(root_actions[:root_count]):
            children = [world.apply(action) for world in roots]
            node_count += len(children)
            root_values[index] = maximize(children, depth - 1, per_root_world - 1)
        means = [
            sum(values) / len(values) if values else float("-inf")
            for values in root_values
        ]
        best = max(range(root_count), key=lambda i: (means[i], root_priorities[i], -i))
        details = [
            {
                "action": root_actions[i],
                "mean_value": means[i],
                "samples": len(root_values[i]),
            }
            for i in range(root_count)
        ]
        simulations_done = sum(len(values) for values in root_values)
    else:  # beam
        root_values = [[] for _ in range(root_count)]
        per_root_world = node_budget // (root_count * worlds)
        for world in roots:
            for index, action in enumerate(root_actions[:root_count]):
                budget = [per_root_world]
                if budget[0] <= 0:
                    raise RuntimeError("Beam budget cannot cover every root action")
                root = world.apply(action)
                node_count += 1
                budget[0] -= 1
                beam = [root]
                for _level in range(1, depth):
                    candidates = []
                    seen = set()
                    for state in beam:
                        if state.terminal(objective):
                            candidates.append(state)
                            continue
                        actions, _, _ = _ranked_actions(state, objective)
                        for next_action in actions[:branching]:
                            if budget[0] <= 0:
                                break
                            next_state = state.apply(next_action)
                            node_count += 1
                            budget[0] -= 1
                            key = next_state.state_hash()
                            if key not in seen:
                                seen.add(key)
                                candidates.append(next_state)
                        if budget[0] <= 0:
                            break
                    candidates.sort(key=value, reverse=True)
                    beam = candidates[:width]
                    if budget[0] <= 0 or not beam:
                        break
                leaf_budget = budget[0] // max(1, len(beam))
                leaf_values = [rollout_value(state, [leaf_budget]) for state in beam]
                root_values[index].append(max(leaf_values, default=value(root)))
        means = [sum(row) / len(row) for row in root_values]
        best = max(range(root_count), key=lambda i: (means[i], root_priorities[i], -i))
        details = [
            {"action": root_actions[i], "mean_value": means[i], "samples": worlds}
            for i in range(root_count)
        ]
        simulations_done = worlds

    return SearchResult(
        action=root_actions[best],
        metrics={
            "algorithm": algorithm,
            "worlds": worlds,
            "depth": depth,
            "simulations": simulations_done,
            "simulation_limit": simulations if algorithm in ("uct", "puct") else None,
            "root_moves_visited": sum(
                bool(d.get("visits", d.get("samples"))) for d in details
            ),
            "branching": branching,
            "width": width,
            "nodes": node_count,
            "node_budget": node_budget,
            "rollout_steps": rollout_steps,
            "leaf_evaluations": leaf_evaluations,
            "value_cache_hits": value_cache_hits,
            "root_actions": details,
            "seconds": time.perf_counter() - started,
        },
    )
