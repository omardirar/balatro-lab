"""All planning starts with player_view. No true game, seed or RNG is accepted."""

import hashlib
from collections import Counter
from itertools import combinations
from math import log1p
from typing import Literal

from jackdaw.core import Game, Legality
from jackdaw.engine.actions import (
    BuyCard,
    CashOut,
    Discard,
    NextRound,
    OpenBooster,
    PickPackCard,
    PlayHand,
    RedeemVoucher,
    Reroll,
    SelectBlind,
    SellCard,
    SkipPack,
    SwapJokersRight,
    UseConsumable,
)
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .context import Context
from .formula import parse, scale
from .store import Deck


class Rule(BaseModel):
    """A small editable policy language, evaluated without Python eval."""

    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    when: Literal["early", "late", "poor", "rich", "always"]
    action: Literal[
        "joker", "planet", "pack", "voucher", "discard", "rental", "scaling"
    ]
    weight: float = Field(ge=-5, le=5)
    deck: Deck | None = None
    min_stake: int = Field(default=1, ge=1, le=8)
    formula: str = Field(default="1", min_length=1, max_length=80)

    @field_validator("formula")
    @classmethod
    def valid(cls, text):
        parse(text)
        return text


class Program(BaseModel):
    discard_mode: Literal["auto", "always", "off"] = "auto"
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    beam: int = Field(default=2, ge=1, le=6)
    samples: int = Field(default=2, ge=0, le=6)
    reserve: int = Field(default=3, ge=0, le=20)
    shop: Literal["legacy", "build"] = "legacy"
    search: Literal["score", "diverse"] = "score"
    rollout: Literal["score", "survival"] = "score"
    consumables: Literal["first", "preview"] = "first"
    rules: list[Rule] = Field(default_factory=list, max_length=8)


def weight(program, g, action, context=None):
    active = {
        "always",
        "early" if g.ante <= 3 else "late",
        "poor" if g.dollars < 10 else "rich",
    }
    return max(
        -5,
        min(
            5,
            sum(
                r.weight * scale(r.formula, g)
                for r in program.rules
                if r.action == action
                and r.when in active
                and (r.deck is None or context and r.deck == context.deck)
                and (r.min_stake == 1 or context and context.stake >= r.min_stake)
            ),
        ),
    )


def plays(g):
    """Exact enumeration in current order. Roll bounds in a sampled world."""
    size = len(g.hand)
    forced = {i for i, c in enumerate(g.hand) if c.ability.get("forced_selection")}
    for n in range(1, min(5, size) + 1):
        for p in combinations(range(size), n):
            if forced.issubset(p):
                yield g.preview_play(p, rolls="low").total, p


def discards(g):
    hand = g.hand
    ranks = Counter(c.rank for c in hand)
    suit = Counter(c.suit for c in hand).most_common(1)[0][0]
    for indices in (
        [i for i, c in enumerate(hand) if c.suit != suit],
        [i for i, c in enumerate(hand) if ranks[c.rank] == 1],
        list(range(len(hand))),
    ):
        action = Discard(tuple(indices[-5:]))
        if indices and not g.check(action):
            yield action


def survival_value(trial, target, played, future):
    if trial.phase == "round_eval":
        return target * (2 + 0.05 * trial.hands_left)
    if trial.phase == "game_over":
        return 0
    progress = min(1, (played + future) / target)
    remaining = max(0, target - played - future)
    projected = min(1, future * max(0, trial.hands_left - 1) / max(1, remaining))
    return target * (progress + 0.35 * projected + 0.5 * (remaining == 0))


def preview_consumable(game, actions, best):
    """Score only player-visible targeted consumables against the current hand."""
    candidates = [
        action
        for action in actions
        if isinstance(action, UseConsumable) and action.target_indices
    ]
    scores = []
    for action in candidates[:12]:
        trial = game.clone()
        trial.step(action)
        score = max((value for value, _ in plays(trial)), default=0)
        if score > best:
            scores.append((score, action))
    return max(scores, key=lambda pair: pair[0])[1] if scores else None


def decision_features(view, g, action):
    hand = view["hand"]
    targets = set(getattr(action, "card_indices", ()))

    def histogram(cards):
        ranks = Counter(c["rank"] for c in cards)
        suits = Counter(c["suit"] for c in cards)
        return [
            *(
                ranks[r] / 5
                for r in (
                    "2",
                    "3",
                    "4",
                    "5",
                    "6",
                    "7",
                    "8",
                    "9",
                    "10",
                    "Jack",
                    "Queen",
                    "King",
                    "Ace",
                )
            ),
            *(suits[s] / 5 for s in ("Hearts", "Clubs", "Diamonds", "Spades")),
            sum(bool(c["debuff"]) for c in cards) / 5,
            sum(c["key"] != "c_base" for c in cards) / 5,
        ]

    kind = (
        g.preview_play(action.card_indices, rolls="low").hand_type
        if isinstance(action, PlayHand)
        else None
    )
    keys = {joker.key for joker in g.jokers}
    item = None
    if isinstance(action, BuyCard):
        item = g.shop_jokers[action.shop_index]
    if isinstance(action, PickPackCard):
        item = g.pack_cards[action.card_index]
    if isinstance(action, SellCard) and action.area == "jokers":
        item = g.jokers[action.card_index]
    types = (
        BuyCard,
        NextRound,
        Reroll,
        OpenBooster,
        RedeemVoucher,
        PickPackCard,
        SkipPack,
        SellCard,
    )
    return [
        *histogram([c for i, c in enumerate(hand) if i in targets]),
        *histogram([c for i, c in enumerate(hand) if i not in targets]),
        *(float(kind == t) for t in sorted(view["hands"])),
        *(float(isinstance(action, t)) for t in types),
        len(keys & SCALING) / 5,
        len(keys & FACE_JOKERS) / 5,
        len(keys & FLUSH_JOKERS) / 5,
        float({"j_photograph", "j_chad"} <= keys),
        float(bool(keys & COPY_JOKERS)),
        float(bool(item and item.rental)),
        float(bool(item and item.key in PREMIUM | SCALING)),
    ]


def continuation(view, choices, context):
    """Bounded counterfactuals from public reconstructions only, sharing draws per choice."""
    scores = [0.0] * len(choices)
    for i in range(2):
        root = Game.from_player_view(view, seed=f"ALT{i:05}")
        for j, (_, action) in enumerate(choices):
            trial = root.clone()
            if trial.check(action):
                continue
            trial.step(action)
            # Advance through a short public continuation to the next scoring decision.
            for _ in range(6):
                if trial.phase in ("game_over", "round_eval", "selecting_hand"):
                    break
                legal = trial.legal_actions(Legality.BALATROBOT)
                step = next(
                    (
                        a
                        for a in legal
                        if isinstance(a, (SelectBlind, NextRound, SkipPack, CashOut))
                    ),
                    None,
                )
                if step is None:
                    break
                trial.step(step)
            if trial.phase == "game_over":
                value = float(trial.won)
            else:
                cash = max(
                    0, trial.dollars - 3 * sum(bool(x.rental) for x in trial.jokers)
                )
                if trial.phase == "selecting_hand":
                    # Score the best follow-up without peeking at any subsequent draw.
                    preview = max((v for v, _ in plays(trial)), default=0)
                    remaining = max(1, trial.blind.chips - trial.chips)
                    progress = min(1.0, preview * max(1, trial.hands_left) / remaining)
                    clearance = 0.6 * float(preview >= remaining) + 0.4 * progress
                else:
                    clearance = float(trial.phase == "round_eval")
                value = (
                    0.68 * clearance
                    + 0.12 * min(1, cash / 25)
                    + 0.1 * min(1, trial.hands_left / 4)
                    + 0.1
                    * min(1, trial.ante / (8 if context.objective == "gold" else 16))
                )
            scores[j] += value / 2
    return scores


def collect_choices(examples, rows, choices, view, context, learning):
    if learning:
        values = continuation(view, choices, context)
        examples.append((rows, max(range(len(rows)), key=values.__getitem__), values))
    else:
        examples.append((rows, max(range(len(rows)), key=lambda i: choices[i][0])))


def sampled_seed(scenario, i):
    if not scenario:
        return f"MC{i:06d}"
    return "M" + hashlib.sha256(f"{scenario}/{i}".encode()).hexdigest()[:7].upper()


def tactical(
    view, g, actions, program, allow_swap, net, examples, context, learning, scenario
):
    ranked = sorted(plays(g), reverse=True)
    best, p = ranked[0]
    target = max(1, g.blind.chips - g.chips)
    if program.consumables == "preview" and best < target:
        consumable = preview_consumable(g, actions, best)
        if consumable is not None:
            return consumable
    if allow_swap and len(g.jokers) > 1:
        swaps = []
        for a in actions:
            if isinstance(a, SwapJokersRight):
                trial = g.clone()
                trial.step(a)
                swaps.append((trial.preview_play(p, rolls="low").total, a))
        if swaps:
            score, swap = max(swaps, key=lambda t: t[0])
            if score > best:
                return swap
    choices = [
        (float(score), PlayHand(cards))
        for score, cards in ranked[: max(2, program.beam)]
    ]
    # One more decision in each independent world. Combine the current hand and
    # next hand, charging discards for the opportunity cost of keeping a hand.
    if program.samples and best < target:
        pool = choices[: program.beam]
        if program.search == "diverse":
            # Preserve the strongest play and use remaining branches for distinct draws.
            selected = {}
            for score, cards in ranked:
                selected.setdefault(len(cards), (float(score), PlayHand(cards)))
                if len(selected) == program.beam:
                    break
            pool = list(selected.values())
            pool.extend(
                item
                for item in choices
                if item not in pool and len(pool) < program.beam
            )
        if program.discard_mode != "off" and any(
            isinstance(a, Discard) for a in actions
        ):
            pool.extend((0, d) for d in dict.fromkeys(discards(g)))
        worlds = [
            Game.from_player_view(view, seed=sampled_seed(scenario, i))
            for i in range(program.samples)
        ]
        choices = []
        for score, a in pool:
            total = 0
            for world in worlds:
                trial = world.clone()
                trial.step(a)
                future = 0
                if trial.phase == "selecting_hand" and trial.round == g.round:
                    future = max(plays(trial))[0]
                if program.rollout == "survival":
                    played = (
                        max(0, trial.chips - g.chips) if isinstance(a, PlayHand) else 0
                    )
                    value = survival_value(trial, target, played, future)
                    if isinstance(a, Discard):
                        value *= 1 + 0.08 * weight(program, g, "discard", context)
                elif isinstance(a, Discard):
                    value = future * (
                        1.05 + 0.1 * weight(program, g, "discard", context)
                    )
                else:
                    value = score + future * 0.55
                total += value
            choices.append((total / len(worlds), a))
    elif (
        program.discard_mode == "always"
        and best < target
        and any(isinstance(a, Discard) for a in actions)
    ):
        # Use only visible keep strength when the sampling budget is zero.
        for action in dict.fromkeys(discards(g)):
            kept = [c for i, c in enumerate(g.hand) if i not in action.card_indices]
            strength = max(Counter(c.suit for c in kept).values(), default=0)
            choices.append(
                (
                    best
                    * (
                        0.7
                        + 0.08 * strength
                        + 0.1 * weight(program, g, "discard", context)
                    ),
                    action,
                )
            )
    if examples is not None or net is not None:
        features = context.features(view)
        rows = [
            [
                g.ante / 8,
                g.hands_left / 5,
                g.discards_left / 4,
                g.dollars / 25,
                len(g.jokers) / 5,
                log1p(target) / 10,
                float(isinstance(a, Discard)),
                len(a.card_indices) / 5,
                log1p(max(0, s)) / 10,
                min(2, s / target),
                *features,
                *decision_features(view, g, a),
            ]
            for s, a in choices
        ]
        if examples is not None:
            collect_choices(examples, rows, choices, view, context, learning)
        if net is not None and best < target:
            estimates = net(rows)
            choices = [
                (s * (1 + 0.2 * e), a)
                for (s, a), e in zip(choices, estimates, strict=True)
            ]
    return max(choices, key=lambda t: t[0])[1]


SCALING = {
    "j_runner",
    "j_green_joker",
    "j_square",
    "j_hologram",
    "j_constellation",
    "j_supernova",
    "j_ride_the_bus",
    "j_vampire",
    "j_campfire",
    "j_trousers",
}
PREMIUM = {
    "j_blueprint",
    "j_brainstorm",
    "j_cavendish",
    "j_chad",
    "j_photograph",
    "j_stencil",
    "j_gros_michel",
}
FLAT_SCORING = {
    "j_joker",
    "j_jolly",
    "j_zany",
    "j_mad",
    "j_crazy",
    "j_droll",
    "j_sly",
    "j_wily",
    "j_clever",
    "j_devious",
    "j_crafty",
    "j_misprint",
    "j_popcorn",
    "j_ice_cream",
    "j_banana",
    "j_blue_joker",
    "j_half",
}
FACE_JOKERS = {
    "j_photograph",
    "j_scary_face",
    "j_smiley",
    "j_business",
    "j_sock_and_buskin",
}
COPY_JOKERS = {"j_blueprint", "j_brainstorm"}
ECONOMY_JOKERS = {"j_golden", "j_egg", "j_delayed_grat", "j_rocket", "j_mail"}
FLUSH_JOKERS = {"j_droll", "j_crafty", "j_ancient", "j_bloodstone", "j_onyx_agate"}


def build_value(g, card, context, view):
    keys = {joker.key for joker in g.jokers if joker.key != card.key}
    key = card.key
    faces = context.deck != "abandoned" or any(
        c["rank"] in ("Jack", "Queen", "King") for c in view["deck"]
    )
    value = 3.5
    if key in FLAT_SCORING:
        value += 4 if g.ante <= 3 or not keys else 1.5
    if key in SCALING:
        value += 4 if g.ante <= 3 or context.objective == "endless" else 2
    if key in PREMIUM:
        value += 4
    if key in FACE_JOKERS and not faces and "j_pareidolia" not in keys:
        value -= 5
    if (
        key == "j_photograph"
        and "j_chad" in keys
        or key == "j_chad"
        and "j_photograph" in keys
    ):
        value += 5
    if key in COPY_JOKERS and not keys - COPY_JOKERS:
        value -= 6
    if key in FLUSH_JOKERS and context.deck == "checkered":
        value += 3
    if key in ECONOMY_JOKERS:
        value += 1.5 if keys and g.ante <= 5 else -1.5
    if card.rental:
        value -= 2.5 if g.dollars < 15 else 1
    if card.perishable:
        value -= 1.5 if g.ante <= 5 else 0.5
    return value


def replacement(g, actions, program, context, view):
    if len(g.jokers) < view["game"]["joker_slots"]:
        return None
    sales = [a for a in actions if isinstance(a, SellCard) and a.area == "jokers"]
    if not sales:
        return None
    sell = min(
        sales, key=lambda a: build_value(g, g.jokers[a.card_index], context, view)
    )
    old = g.jokers[sell.card_index]
    for index, card in enumerate(g.shop_jokers):
        if card.key.startswith("j_") and card.cost <= g.dollars + old.sell_cost:
            gain = build_value(g, card, context, view) - build_value(
                g, old, context, view
            )
            if gain >= 4 and build_value(g, card, context, view) >= 6:
                trial = g.clone()
                trial.step(sell)
                buy = BuyCard(index)
                if (
                    not trial.check(buy)
                    and purchase(trial, buy, program, context, view) > 0
                ):
                    return sell
    return None


PLANETS = {
    "c_pluto",
    "c_mercury",
    "c_uranus",
    "c_venus",
    "c_mars",
    "c_saturn",
    "c_jupiter",
    "c_earth",
    "c_neptune",
    "c_planet_x",
    "c_ceres",
    "c_eris",
}


def purchase(g, a, program, context, view):
    if isinstance(a, NextRound):
        return 0
    if isinstance(a, SkipPack):
        return -1
    if isinstance(a, Reroll) and program.shop == "build":
        cost = view["current_round"]["reroll_cost"]
        return (
            1.25 if cost <= 5 and g.dollars >= cost + max(12, program.reserve) else -1
        )
    if isinstance(a, BuyCard):
        c = g.shop_jokers[a.shop_index]
    elif isinstance(a, PickPackCard):
        c = g.pack_cards[a.card_index]
    elif isinstance(a, OpenBooster):
        c = g.shop_boosters[a.card_index]
    elif isinstance(a, RedeemVoucher):
        c = g.shop_vouchers[a.card_index]
    else:
        return -100
    price = 0 if isinstance(a, PickPackCard) else c.cost
    # Discount missed interest and rental payments over two antes.
    horizon = 6 if context.objective == "endless" else min(6, max(1, 3 * (9 - g.ante)))
    economy = view["game"]

    def projection(cash, rental):
        projected = 0
        for turn in range(horizon):
            interest = (
                0
                if context.deck == "green"
                else economy["interest_amount"]
                * min(economy["interest_cap"] // 5, max(0, cash // 5))
            )
            income = interest - economy["rental_rate"] * int(rental)
            projected += income * (0.8**turn)
            cash += income + 4
        return projected

    cost = 0.35 * price + 0.45 * (
        projection(g.dollars, False) - projection(g.dollars - price, c.rental)
    )
    if price and g.jokers and g.dollars - price < program.reserve:
        cost += 3
    key = c.key
    if key.startswith("j_"):
        value = 5 + weight(program, g, "joker", context) + 5 * (key in PREMIUM)
        if key in SCALING:
            value += (
                4 if context.objective == "endless" else max(0, 4 - g.ante)
            ) + weight(program, g, "scaling", context)
        if c.rental:
            value += weight(program, g, "rental", context)
        if c.perishable:
            value -= 1
        if program.shop == "build":
            value += build_value(g, c, context, view) - 5 - 5 * (key in PREMIUM)
    elif key.startswith("p_"):
        value = (
            5 if "buffoon" in key and len(g.jokers) < economy["joker_slots"] else 2
        ) + weight(program, g, "pack", context)
    elif key.startswith("v_"):
        value = 4 + weight(program, g, "voucher", context)
    elif key in PLANETS:
        value = 2 + weight(program, g, "planet", context)
    else:
        value = 1.5
    return value - cost


def decide(
    view,
    program,
    objective="gold",
    allow_swap=True,
    net=None,
    examples=None,
    *,
    learning=False,
    scenario="",
):
    context = Context.from_view(view, objective)
    g = Game.from_player_view(view, seed="THOUGHT")
    actions = g.legal_actions(Legality.BALATROBOT)
    for a in actions:
        if isinstance(a, (SelectBlind, CashOut)):
            return a
        if isinstance(a, UseConsumable) and (
            (
                g.phase == "selecting_hand"
                and (program.consumables == "first" or not a.target_indices)
            )
            or g.consumables[a.card_index].key in PLANETS
        ):
            return a
    if g.phase == "selecting_hand":
        return tactical(
            view,
            g,
            actions,
            program,
            allow_swap,
            net,
            examples,
            context,
            learning,
            scenario,
        )
    if (learning or getattr(net, "shops", False)) and g.phase in (
        "shop",
        "pack_opening",
    ):
        options = [
            (purchase(g, a, program, context, view), a)
            for a in actions
            if isinstance(
                a,
                (
                    BuyCard,
                    OpenBooster,
                    PickPackCard,
                    NextRound,
                    SkipPack,
                    RedeemVoucher,
                    Reroll,
                ),
            )
        ]
        if program.shop == "build" and g.phase == "shop":
            sell = replacement(g, actions, program, context, view)
            if sell is not None:
                options.append((1.0, sell))
        options = sorted(
            (item for item in options if item[0] > -100), key=lambda x: -x[0]
        )[:9]
        if len(options) > 1:
            rows = [
                [
                    g.ante / 8,
                    g.hands_left / 5,
                    g.discards_left / 4,
                    g.dollars / 25,
                    len(g.jokers) / 5,
                    0,
                    0,
                    0,
                    log1p(max(0, s)) / 10,
                    s / 10,
                    *context.features(view),
                    *decision_features(view, g, a),
                ]
                for s, a in options
            ]
            if learning and examples is not None:
                collect_choices(examples, rows, options, view, context, True)
            if getattr(net, "shops", False):
                estimates = net(rows)
                return max(
                    zip(options, estimates, strict=True),
                    key=lambda p: p[0][0] + 4 * p[1],
                )[0][1]
    if program.shop == "build" and g.phase == "shop":
        sale = replacement(g, actions, program, context, view)
        if sale is not None:
            return sale
    return max(actions, key=lambda a: purchase(g, a, program, context, view))
