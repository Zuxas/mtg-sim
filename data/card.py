"""
card.py — Card object model + tag system

Each Card represents one MTG card with structured fields pulled from Scryfall
plus a computed tag set the APL uses for decision-making.
"""

from dataclasses import dataclass, field
from typing import Optional


# ---------------------------------------------------------------------------
# Tag constants — add as needed for new archetypes
# ---------------------------------------------------------------------------

class Tag:
    LAND          = "land"
    BASIC_LAND    = "basic_land"
    FETCH_LAND    = "fetch_land"
    CREATURE      = "creature"
    INSTANT       = "instant"
    SORCERY       = "sorcery"
    ARTIFACT      = "artifact"
    ENCHANTMENT   = "enchantment"
    PLANESWALKER  = "planeswalker"

    # Functional roles (archetype-specific, set manually or via oracle text parsing)
    ONE_DROP      = "one_drop"
    TWO_DROP      = "two_drop"
    THREE_DROP    = "three_drop"
    THREAT        = "threat"
    REMOVAL       = "removal"
    CANTRIP       = "cantrip"
    DISCARD       = "discard"
    COUNTER        = "counter"
    RAMP          = "ramp"
    COMBO_PIECE   = "combo_piece"
    ANTHEM        = "anthem"
    LORDS         = "lords"


# ---------------------------------------------------------------------------
# Card dataclass
# ---------------------------------------------------------------------------

# eq=False: a card is a game object, not a value. Two Ocelot Prides are two
# permanents, and `zone.remove(card)` must take out THAT one. With the default
# dataclass equality it took out the first card whose fields matched, and
# bonuses kept as plain attributes (lord bonus, mobilize flag) are not fields.
@dataclass(eq=False)
class Card:
    # Core identity (from Scryfall)
    name: str
    mana_cost: str                          # e.g. "{1}{W}{W}"
    cmc: float                              # converted mana cost
    type_line: str                          # e.g. "Creature — Human Soldier"
    oracle_text: str = ""
    power: Optional[str] = None            # None for non-creatures
    toughness: Optional[str] = None
    colors: list[str] = field(default_factory=list)   # ["W", "U", "B", "R", "G"]
    color_identity: list[str] = field(default_factory=list)
    scryfall_id: str = ""

    # Computed tags (set by tagger or manually for archetype APLs)
    tags: set[str] = field(default_factory=set)

    # +1/+1 counters (updated by lord ETB triggers)
    counters: int = 0

    # Saga lore counters (Stage 1 of T1.3+T1.4 transform arc, 2026-04-26).
    # SEPARATE from `counters` (which is +1/+1) -- they previously shared
    # `counters` in engine/sagas.py, which was harmless while sagas
    # exiled at chapter III but would have inflated post-transform
    # creature P/T (e.g. Etching of Kumano 2/2 + 3 lore = 5/5 incorrectly)
    # once the transform mechanic landed. Migrated to a dedicated field.
    lore_counters: int = 0

    # Planeswalker loyalty (Stage 1 of T1.3+T1.4). 0 for non-planeswalkers.
    # Initialized from card_db card_faces[N].loyalty when present.
    loyalty: int = 0

    # Impending time counters (Duskmourn Overlord cycle). >0 means the
    # permanent was cast for its impending cost and isn't a creature
    # until all are removed. Ticks down once per controller's end step.
    time_counters: int = 0

    # For clone effects — name of the card being copied
    copying: Optional[str] = None

    # --- Permanent state tracking (Phase 0A) ---
    # Summoning sickness — True until controller's next untap step
    summoning_sickness: bool = False
    # Tapped state — lands tap for mana, creatures tap to attack
    tapped: bool = False
    # Which turn this permanent entered the battlefield (0 = not on battlefield)
    turn_entered: int = 0

    # --- DFC / transform fields (Stage 1 of T1.3+T1.4 transform arc) ---
    # is_transformed flips True after gs.transform(card) mutates the card
    # in place to its back face. front_face / back_face are populated at
    # deck-load time from card_db.card_faces (2 faces for DFC cards,
    # both None for single-face cards). Each is the raw Scryfall face
    # dict with name / type_line / oracle_text / power / toughness /
    # mana_cost / loyalty / keywords.
    is_transformed: bool = False
    front_face: Optional[dict] = None
    back_face: Optional[dict] = None

    def __post_init__(self):
        self._auto_tag()

    def _auto_tag(self):
        """Populate basic tags from type_line and cmc."""
        t = self.type_line.lower()
        if "land" in t:
            self.tags.add(Tag.LAND)
            if "basic" in t:
                self.tags.add(Tag.BASIC_LAND)
        if "creature" in t:
            self.tags.add(Tag.CREATURE)
        if "instant" in t:
            self.tags.add(Tag.INSTANT)
        if "sorcery" in t:
            self.tags.add(Tag.SORCERY)
        if "artifact" in t:
            self.tags.add(Tag.ARTIFACT)
        if "enchantment" in t:
            self.tags.add(Tag.ENCHANTMENT)
        if "planeswalker" in t:
            self.tags.add(Tag.PLANESWALKER)

        # CMC drop tags (non-land only)
        if Tag.LAND not in self.tags:
            if self.cmc <= 1:
                self.tags.add(Tag.ONE_DROP)
            elif self.cmc == 2:
                self.tags.add(Tag.TWO_DROP)
            elif self.cmc == 3:
                self.tags.add(Tag.THREE_DROP)

    def has(self, *tags: str) -> bool:
        """Check if card has all of the given tags."""
        return all(t in self.tags for t in tags)

    # -- Keyword sources (#191) ---------------------------------------------
    # `tags` stays the one set everything reads. `_kw_sources` records, per
    # keyword some effect that ENDS granted, who holds it: the ending effects
    # by their source name, and None for anything that holds it for good
    # (printed, or a grant with no end). The keyword goes away only when the
    # last holder does. Keywords no ending effect ever touched are not in
    # the table and behave exactly as a plain set entry.

    # The table is replaced, never edited in place, and holds frozensets: a
    # copy.copy of a card in play (clones, per-game copies) shares it, and
    # must not see the other's grants.

    def grant_keyword(self, kw: str, source=None) -> None:
        """Give the card `kw`. `source` names an effect that will end and
        call revoke_keyword/revoke_source with the same name; None means for
        good, "eot" until end of turn (the cleanup step ends it)."""
        table = self.__dict__.get("_kw_sources") or {}
        if kw not in self.tags:
            self.tags.add(kw)
            holders = frozenset()      # an old entry is stale: it was stripped
            if source is None:
                if kw in table:
                    self._kw_sources = {k: v for k, v in table.items() if k != kw}
                return
        elif kw in table:
            holders = table[kw]
        elif source is None:
            return                     # already had it, nothing ends it
        else:
            holders = frozenset({None})  # already had it from something lasting
        self._kw_sources = {**table, kw: holders | {source}}

    def revoke_keyword(self, kw: str, source) -> None:
        """The effect `source` ends: take `kw` away unless something else
        still gives it."""
        s = self.__dict__.get("_stripped")
        if s is not None and kw in s[1]:      # held while stripped: ends there too
            self._stripped = (s[0], {**s[1], kw: s[1][kw] - {source}}, *s[2:])
        table = self.__dict__.get("_kw_sources")
        if not table or kw not in table:
            return
        holders = table[kw] - {source}
        rest = {k: v for k, v in table.items() if k != kw}
        if holders:
            rest[kw] = holders
        else:
            self.tags.discard(kw)
        self._kw_sources = rest

    def revoke_source(self, source) -> None:
        """The effect `source` ends: every keyword it gave goes, unless
        something else still gives it. EOT ("eot") is the source of every
        "until end of turn" grant; the cleanup step ends it."""
        s = self.__dict__.get("_stripped")
        held = list(s[1].items()) if s is not None else []
        for kw, holders in list(self.__dict__.get("_kw_sources", {}).items()) + held:
            if source in holders:
                self.revoke_keyword(kw, source)

    def animate(self, power, toughness, keywords=()) -> None:
        """A land becomes a creature until end of turn (manlands)."""
        if self.__dict__.get("_animated_from") is None:
            self._animated_from = (self.power, self.toughness, self.type_line,
                                   Tag.CREATURE in self.tags)
        self.power, self.toughness = str(power), str(toughness)
        if " Creature" not in (self.type_line or ""):
            self.type_line = (self.type_line or "") + " Creature"
        self.tags.add(Tag.CREATURE)
        for kw in keywords:
            self.grant_keyword(kw, "animated")

    def end_animation(self) -> bool:
        """Back to what it was before animate(); True if it was animated.
        Cleanup and leaving the battlefield both end it."""
        base = self.__dict__.get("_animated_from")
        if base is None:
            return False
        self.power, self.toughness, self.type_line, was_creature = base
        s = self.__dict__.get("_stripped")
        if s is not None:              # a strip's restore must not bring back the animated P/T
            self._stripped = (*s[:2], base[0], base[1])
        if not was_creature:
            self.tags.discard(Tag.CREATURE)
        self.revoke_source("animated")
        self._animated_from = None
        return True

    def strip_abilities(self, keywords, power=None, toughness=None) -> None:
        """Loses all abilities (Azure Beastbinder): bonuses off, the given
        keywords off, base P/T set if given. restore_abilities undoes it.
        Stripping a stripped card keeps the first snapshot.
        The holders of a stripped keyword move into the snapshot: they still
        own it (and still end there), but no longer show it. A grant made
        while stripped starts a fresh entry and shows."""
        if self.__dict__.get("_stripped") is not None:
            return
        for flag, args in list(self.__dict__.get("_bonuses", {}).items()):
            self.set_bonus(flag, False, *args)
        table = self.__dict__.get("_kw_sources") or {}
        gone = tuple(k for k in keywords if k in self.tags)
        self._stripped = (gone, {k: table[k] for k in gone if k in table},
                          self.power, self.toughness)
        self._kw_sources = {k: v for k, v in table.items() if k not in gone}
        self._abilities_stripped = True
        for kw in gone:
            self.tags.discard(kw)
        if power is not None:
            self.power, self.toughness = power, toughness

    def restore_abilities(self) -> None:
        """The strip ends. A keyword an ending effect gave comes back only
        if that effect is still on (it may have ended meanwhile); bonuses
        come back at the next continuous check."""
        s = self.__dict__.get("_stripped")
        self._abilities_stripped = False
        if s is None:
            return
        gone, held, power, toughness = s
        self._stripped = None
        for kw in gone:
            old = held.get(kw, frozenset({None}))   # untracked = printed, for good
            if not old:
                continue                            # every old holder ended meanwhile
            table = self.__dict__.get("_kw_sources") or {}
            if kw in table:                         # also granted while stripped
                self._kw_sources = {**table, kw: table[kw] | old}
            elif kw in self.tags:                   # granted for good while stripped
                pass
            elif old != frozenset({None}):
                self._kw_sources = {**table, kw: old}
            self.tags.add(kw)
        self.power, self.toughness = power, toughness

    def set_bonus(self, flag: str, on: bool, power: int, toughness: int,
                  keywords=()) -> bool:
        """Switch a conditional +P/+T and keywords on or off, once per
        change; True when it changed. `flag` is the attribute that says it
        is on, and the source its keywords are granted under."""
        if on == bool(getattr(self, flag, False)):
            return False
        setattr(self, flag, on)
        sign = 1 if on else -1
        if power or toughness:
            self.power = str(int(self.power or 0) + sign * power)
            self.toughness = str(int(self.toughness or 0) + sign * toughness)
        for kw in keywords:
            (self.grant_keyword if on else self.revoke_keyword)(kw, flag)
        bonuses = {k: v for k, v in self.__dict__.get("_bonuses", {}).items() if k != flag}
        if on:
            bonuses[flag] = (power, toughness, tuple(keywords))
        self._bonuses = bonuses        # replaced, not edited: see _kw_sources
        return True

    def left_battlefield(self) -> None:
        """It is a new object now (rule 400.7): every bonus and every
        keyword an ending effect gave it is gone. Called by every way off
        the battlefield (engine.zones.move_off)."""
        if self.__dict__.get("_abilities_stripped"):
            self.restore_abilities()
        self.end_animation()
        for flag, args in list(self.__dict__.get("_bonuses", {}).items()):
            self.set_bonus(flag, False, *args)
        pump = self.__dict__.get("_pump_until_eot", 0)   # held in counters
        if pump:
            self.counters -= pump
            self._pump_until_eot = 0
        for kw, holders in list(self.__dict__.get("_kw_sources", {}).items()):
            for source in [s for s in holders if s is not None]:
                self.revoke_keyword(kw, source)

    def is_land(self) -> bool:
        return Tag.LAND in self.tags

    def is_castable(self, available_mana: int) -> bool:
        """Simplified check — used when no ManaPool available."""
        return self.cmc <= available_mana and not self.is_land()

    def is_castable_with_pool(self, pool) -> bool:
        """
        Full color pip validation against a ManaPool.
        Parses mana cost string e.g. '{2}{W}{U}' and checks pip by pip.
        """
        if self.is_land():
            return False
        return pool.can_pay(self.mana_cost, self.cmc)

    def effective_power(self) -> int:
        """Base power + +1/+1 counters + Lord/static bonuses."""
        lord_bonus = getattr(self, "_lord_power_bonus", 0)
        try:
            return int(self.power or 0) + self.counters + lord_bonus
        except ValueError:
            return self.counters + lord_bonus

    def effective_toughness(self) -> int:
        """Base toughness + +1/+1 counters + Lord/static bonuses."""
        lord_bonus = getattr(self, "_lord_toughness_bonus", 0)
        try:
            return int(self.toughness or 0) + self.counters + lord_bonus
        except ValueError:
            return self.counters + lord_bonus

    def __repr__(self):
        return f"Card({self.name!r}, cmc={self.cmc}, tags={self.tags})"


# ---------------------------------------------------------------------------
# Quick test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    thalia = Card(
        name="Thalia, Guardian of Thraben",
        mana_cost="{1}{W}",
        cmc=2,
        type_line="Legendary Creature — Human Soldier",
        oracle_text="First strike\nNoncreature spells cost {1} more to cast.",
        power="2",
        toughness="1",
        colors=["W"],
    )
    thalia.tags.add(Tag.THREAT)
    thalia.tags.add(Tag.LORDS)

    print(thalia)
    print("Is creature:", thalia.has(Tag.CREATURE))
    print("Is 2-drop:", thalia.has(Tag.TWO_DROP))
    print("Castable with 2 mana:", thalia.is_castable(2))
    print("Castable with 1 mana:", thalia.is_castable(1))
