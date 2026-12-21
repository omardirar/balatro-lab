"""Configuration and mechanics at the player-visible decision boundary."""

from collections import Counter
from dataclasses import asdict, dataclass
from typing import get_args

from .store import Spec

DECKS = get_args(Spec.model_fields["deck"].annotation)
DECK_MECHANICS = dict(
    zip(
        DECKS,
        (
            "+1 discard",
            "+1 hand",
            "+$10 starting cash",
            "Unused hands and discards pay cash, with no interest",
            "+1 Joker slot and -1 hand",
            "Crystal Ball and two Fools",
            "Telescope and -1 consumable slot",
            "Hex and Spectrals in shops",
            "No face cards in starting deck",
            "Starting deck contains only Hearts and Spades",
            "Tarot Merchant, Planet Merchant and Overstock",
            "+2 hand size and -1 Joker slot",
            "Double Tag after defeating a boss",
            "Balances chips and mult, doubles blind requirements",
            "Random starting ranks and suits",
        ),
        strict=True,
    )
)
STAKES = (
    "Base rules",
    "Small Blind pays no blind reward",
    "Faster blind scaling",
    "Eternal Jokers",
    "-1 discard",
    "Faster blind scaling",
    "Perishable Jokers",
    "Rental Jokers",
)


@dataclass(frozen=True)
class Context:
    deck: str
    stake: int
    objective: str

    @classmethod
    def from_view(cls, view, objective):
        run = view["run"]
        return cls(run["back"].removeprefix("b_"), run["stake"], objective)

    def record(self):
        return {
            **asdict(self),
            "deck_mechanic": DECK_MECHANICS[self.deck],
            "stake_modifiers": STAKES[1 : self.stake],
        }

    def features(self, view):
        game = view["game"]
        round_ = view["current_round"]
        cards = view["deck"]
        suits = Counter(card["suit"] for card in cards)
        ranks = Counter(card["rank"] for card in cards)
        size = max(1, len(cards))
        return [
            DECKS.index(self.deck),
            self.stake - 1,
            float(self.objective == "endless"),
            *(float(self.stake >= level) for level in range(2, 9)),
            game["hand_size"] / 10,
            game["joker_slots"] / 8,
            game["consumable_slots"] / 5,
            game["interest_amount"] / 3,
            game["interest_cap"] / 50,
            game["rental_rate"] / 5,
            round_["reroll_cost"] / 20,
            len(cards) / 52,
            len(view["consumables"]) / 5,
            len(view["vouchers"]) / 16,
            len(view["tags"]) / 8,
            *(suits[suit] / size for suit in ("Spades", "Hearts", "Clubs", "Diamonds")),
            sum(ranks[rank] for rank in ("Jack", "Queen", "King")) / size,
            max(ranks.values(), default=0) / size,
            *(hand["level"] / 10 for _, hand in sorted(view["hands"].items())),
        ]


# 49 legacy fields plus selected and kept card histograms, action and build data.
FEATURES = 49 + 2 * (13 + 4 + 2) + 12 + 8 + 7
