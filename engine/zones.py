"""
zones.py — Zone manager

Tracks all card zones for a single player:
  Library, Hand, Battlefield, Graveyard, Exile

All zones are plain lists of Card objects.
The library is a mutable list — the APL pops from index 0 (top).
"""

import random
from dataclasses import dataclass, field, fields
from data.card import Card, Tag


def is_token(card) -> bool:
    return getattr(card, "is_token", False) or "Token" in (card.type_line or "").split()


def move_off(battlefield: list, card, dest: list, at: int | None = None) -> None:
    """Take a permanent off a battlefield list and put it in `dest` (at index
    `at`, default the end). A token ceases to exist instead (rule 111.7): it
    is not added anywhere. Whatever bonuses and ending keyword grants it had
    come off first (Card.left_battlefield)."""
    battlefield.remove(card)
    reset = getattr(card, "left_battlefield", None)
    if reset:
        reset()
    if not is_token(card):
        dest.append(card) if at is None else dest.insert(at, card)


_CARD_FIELDS = frozenset(f.name for f in fields(Card))
_RETURNS_AS_ENCHANTMENT = "dies, if it was a creature, return it to the battlefield"


def dies(battlefield: list, graveyard: list, card) -> None:
    """A permanent is put into the graveyard from the battlefield, with the
    one death trigger the engine dispatches (#191): the Enduring cycle
    ("When ~ dies, if it was a creature, return it to the battlefield ...
    It's an enchantment."). It comes back as a non-creature enchantment and
    keeps its other abilities. Tokens cease to exist as in move_off."""
    move_off(battlefield, card, graveyard)
    if (_RETURNS_AS_ENCHANTMENT in (card.oracle_text or "")
            and Tag.CREATURE in card.tags and card in graveyard):
        graveyard.remove(card)
        # It returns as a new object: nothing it carried on the battlefield
        # comes with it. Every attribute that is not a printed field is state
        # some effect hung on the card (bonus flags, attack markers).
        for extra in [k for k in vars(card) if k not in _CARD_FIELDS]:
            delattr(card, extra)
        card.counters = card.lore_counters = card.time_counters = 0
        card.tapped = card.summoning_sickness = False
        card.tags.discard(Tag.CREATURE)
        card.type_line = "Enchantment"
        card.power = card.toughness = None
        battlefield.append(card)


def leave_battlefield(owner, card, to: str = "graveyard", at: int | None = None) -> None:
    """The one way a permanent leaves the battlefield (#191).

    `owner` is whoever controls it: anything with `.zones` (a GameState, a
    match view). `to` is the zone name: "graveyard", "exile", "hand" or
    "library" (`at=0` for the front of the list, default the end).
    Handles what every hand-written remove/append pair forgot: tokens cease
    to exist, and the controller is told a permanent left (revolt).

    Cards compare by identity (data.card.Card is eq=False), so the exact
    object leaves, never a same-named copy.
    Not modelled: owner against controller. A stolen permanent goes to the
    zones of whoever controls it, as it did before this function existed.
    Death triggers: only the Enduring cycle (see dies()). Any other is still
    the calling handler's own bookkeeping."""
    if to == "graveyard":
        dies(owner.zones.battlefield, owner.zones.graveyard, card)
    else:
        move_off(owner.zones.battlefield, card, getattr(owner.zones, to), at)
    told = getattr(owner, "permanent_left", None)
    if told:
        told()


@dataclass
class Zones:
    library:     list[Card] = field(default_factory=list)
    hand:        list[Card] = field(default_factory=list)
    battlefield: list[Card] = field(default_factory=list)
    graveyard:   list[Card] = field(default_factory=list)
    exile:       list[Card] = field(default_factory=list)

    # -----------------------------------------------------------------------
    # Library
    # -----------------------------------------------------------------------

    def shuffle(self):
        random.shuffle(self.library)

    def draw(self, n: int = 1) -> list[Card]:
        """Draw n cards from top of library to hand. Returns drawn cards."""
        drawn = []
        for _ in range(n):
            if not self.library:
                break
            card = self.library.pop(0)
            self.hand.append(card)
            drawn.append(card)
        return drawn

    def library_size(self) -> int:
        return len(self.library)

    # -----------------------------------------------------------------------
    # Hand
    # -----------------------------------------------------------------------

    def hand_size(self) -> int:
        return len(self.hand)

    def lands_in_hand(self) -> list[Card]:
        return [c for c in self.hand if c.is_land()]

    def nonlands_in_hand(self) -> list[Card]:
        return [c for c in self.hand if not c.is_land()]

    def cards_in_hand_with_tag(self, *tags: str) -> list[Card]:
        return [c for c in self.hand if c.has(*tags)]

    def remove_from_hand(self, card: Card):
        self.hand.remove(card)

    def bottom_cards(self, cards: list[Card]):
        """Put a list of cards on the bottom of the library (London Mulligan)."""
        for card in cards:
            self.hand.remove(card)
            self.library.append(card)

    # -----------------------------------------------------------------------
    # Battlefield
    # -----------------------------------------------------------------------

    def lands_on_battlefield(self) -> list[Card]:
        return [c for c in self.battlefield if c.is_land()]

    def creatures_on_battlefield(self) -> list[Card]:
        return [c for c in self.battlefield if c.has(Tag.CREATURE)]

    def permanents_with_tag(self, *tags: str) -> list[Card]:
        return [c for c in self.battlefield if c.has(*tags)]

    def play_from_hand(self, card: Card):
        """Move a card from hand to battlefield.

        A card that was cast for its impending cost earlier and went back to
        hand is a new object now (CR 400.7): it is a creature again and has
        no time counters. cast_impending() does not come through here; it
        sets that state itself."""
        if getattr(card, "_impending_creature", False):
            card.tags.add(Tag.CREATURE)
            card._impending_creature = False
        card.time_counters = 0
        self.remove_from_hand(card)
        self.battlefield.append(card)

    def cast_to_graveyard(self, card: Card):
        """Cast a non-permanent (instant/sorcery) — goes to graveyard after resolving."""
        self.remove_from_hand(card)
        self.graveyard.append(card)

    def destroy(self, card: Card):
        move_off(self.battlefield, card, self.graveyard)

    def exile_permanent(self, card: Card):
        move_off(self.battlefield, card, self.exile)

    # -----------------------------------------------------------------------
    # Utility
    # -----------------------------------------------------------------------

    def count_lands_in_play(self) -> int:
        return len(self.lands_on_battlefield())

    def land_types_in_play(self) -> set[str]:
        """Return set of basic land types on battlefield (Plains, Island, etc.)."""
        types = set()
        for card in self.lands_on_battlefield():
            t = card.type_line.lower()
            for basic in ("plains", "island", "swamp", "mountain", "forest"):
                if basic in t:
                    types.add(basic.capitalize())
        return types

    def __repr__(self):
        return (
            f"Zones(lib={len(self.library)}, hand={len(self.hand)}, "
            f"bf={len(self.battlefield)}, gy={len(self.graveyard)}, "
            f"ex={len(self.exile)})"
        )
