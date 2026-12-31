"""
apl/ruby_storm_match.py -- Ruby Storm in a match (Modern).

The plan: put a cost reducer into play (Ruby Medallion, Ral), then in one turn chain
rituals, card-flow spells and Past in Flames, and finish with Grapeshot (from hand or
fetched with Wish) for the storm count.

The pilot before this one cast every spell it could every turn, rituals included, and
the Grapeshot whenever it was castable; it killed a do-nothing opponent on turn 15 and
won 0 games in 200 against Boros Energy. This one holds its rituals until the turn it
goes off.

Measured 2026-12-31 on the post-ban list (2 Wish, no Grapeshot main): against an opponent
that does nothing it wins 221 of 300, average kill turn 10.6, and loses the other 79 by
running out of library; a real pilot kills around turn 4. Its chains often end a few
points short (storm 14-17) with no second finisher. NOT YET a believable Storm deck.
What a real pilot does that this does not: Grapeshot again from the graveyard after
Past in Flames, Wish for Empty the Warrens, Desperate Ritual spliced onto Hex Magic,
Artist's Talent, and judging the whole chain before starting it.

Known gaps (ponytail): the chain is paid for and resolved here, not through the stack,
so none of it can be countered; mana is counted as a number, not by colour; Wish always
finds Grapeshot or Past in Flames; Artist's Talent is not played;
a land exiled by an impulse spell is played only if the land drop is free; Ral's
flipped side is used for -8 the turn he flips and then dropped.
"""
import random

from data.card import Tag
from apl.match_apl import MatchAPL
from engine.match_state import safe_power

RUBY_MEDALLION = "Ruby Medallion"
RAL = "Ral, Monsoon Mage"
DESPERATE_RITUAL = "Desperate Ritual"
PYRETIC_RITUAL = "Pyretic Ritual"
MANAMORPHOSE = "Manamorphose"
RECKLESS_IMPULSE = "Reckless Impulse"
WRENNS_RESOLVE = "Wrenn's Resolve"
GLIMPSE_THE_IMPOSSIB = "Glimpse the Impossible"
TWINNED_VISION = "Twinned Vision"
HEX_MAGIC = "Hex Magic"
VALAKUT_AWAKENING = "Valakut Awakening"
PAST_IN_FLAMES = "Past in Flames"
WISH = "Wish"
GRAPESHOT = "Grapeshot"

REDUCERS = (RUBY_MEDALLION, RAL)
RITUALS = (DESPERATE_RITUAL, PYRETIC_RITUAL)
IMPULSES = {RECKLESS_IMPULSE: 2, WRENNS_RESOLVE: 2, GLIMPSE_THE_IMPOSSIB: 3}   # cards exiled
# Total mana of each spell before reducers (oracle mana costs).
BASE_COST = {
    DESPERATE_RITUAL: 2, PYRETIC_RITUAL: 2, MANAMORPHOSE: 2, RECKLESS_IMPULSE: 2,
    WRENNS_RESOLVE: 2, GLIMPSE_THE_IMPOSSIB: 3, TWINNED_VISION: 2, HEX_MAGIC: 3,
    PAST_IN_FLAMES: 4, WISH: 3, GRAPESHOT: 2, VALAKUT_AWAKENING: 3,
}
PIF_FLASHBACK = 5
# What to cast first: cards (they may find the finisher), then mana, then the graveyard.
ORDER = (MANAMORPHOSE, RECKLESS_IMPULSE, WRENNS_RESOLVE, GLIMPSE_THE_IMPOSSIB, TWINNED_VISION,
         DESPERATE_RITUAL, PYRETIC_RITUAL, PAST_IN_FLAMES, HEX_MAGIC, VALAKUT_AWAKENING)


class RubyStormMatchAPL(MatchAPL):
    WANTS_STORM = True          # the match loop moves gs.damage_dealt to the opponent's life
    name = "Ruby Storm"
    win_condition_damage = 20
    max_turns = 12

    def __init__(self):
        self._playable = []     # (card, last turn it may be played): exiled by an impulse spell
        self._dying = False     # their board kills us next turn: fire whatever we have
        self._going = False
        self._free = []

    def keep(self, hand, mulligans, on_play):
        if len(hand) <= 4:
            return True
        lands = sum(1 for c in hand if c.is_land())
        if lands < 1 or lands > 4:
            return False
        names = [c.name for c in hand]
        reducer = any(n in REDUCERS for n in names)
        rituals = sum(1 for n in names if n in RITUALS)
        flow = sum(1 for n in names if n in IMPULSES or n in (MANAMORPHOSE, TWINNED_VISION))
        if lands >= 2 and (reducer or rituals >= 1 or flow >= 1):
            return True
        return mulligans >= 2

    def bottom(self, hand, n):
        lands = [c for c in hand if c.is_land()]
        spells = sorted([c for c in hand if not c.is_land()],
                        key=lambda c: (c.name in REDUCERS, c.name in RITUALS))
        return (lands[3:] + spells)[:n]

    def main_phase(self, gs):
        self.main_phase_match(gs, None)

    def main_phase2(self, gs):
        """Nothing: the inherited default would cast the rituals this pilot is holding."""

    # ------------------------------------------------------------------ the turn
    def main_phase_match(self, gs, opponent):
        if gs.turn <= 1:
            self._playable = []                       # a pilot object is reused across games
        self._playable = [(c, t) for c, t in self._playable
                          if t >= gs.turn and c in gs.zones.exile]
        self._play_land_if_able(gs)
        gs.tap_lands()

        # Reducers go through the engine (they are permanents). One a turn unless going off.
        cast = 0
        for c in list(gs.zones.hand):
            if c.name in REDUCERS and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                if c.name == RAL and any(x.name == RAL for x in gs.zones.battlefield):
                    continue                          # legendary
                if gs.cast_spell(c):
                    cast += 1
        mana = gs.mana_pool.total()
        reducers = sum(1 for c in gs.zones.battlefield if c.name in REDUCERS)

        their_power = 0
        if opponent is not None:
            their_power = sum(safe_power(c) for c in opponent.zones.battlefield
                              if c.has(Tag.CREATURE) and not c.is_land())
        self._dying = their_power >= gs.life
        self._go_off(gs, opponent, reducers, mana, cast)

    def _sources(self, gs, flashback):
        """Cards castable now: hand, impulse exile, and after Past in Flames the graveyard."""
        out = [(c, "hand") for c in gs.zones.hand if c.name in BASE_COST]
        out += [(c, "exile") for c, _t in self._playable
                if c in gs.zones.exile and c.name in BASE_COST]
        out = [(c, "free") for c in getattr(self, "_free", ()) if c in gs.zones.exile] + out
        out += [(c, "graveyard") for c in flashback if c in gs.zones.graveyard]
        return out

    def _committed(self, gs, flashback):
        """Spend the rituals? Only with a way to win this turn in reach: Grapeshot or Wish
        castable, or Past in Flames with rituals and card flow to dig with, or when the
        other side kills us next turn anyway. Card flow is cast on any turn; the old
        version spent four rituals on turn 3 with nothing to do with the mana."""
        names = [c.name for c, _z in self._sources(gs, flashback)]
        if GRAPESHOT in names or WISH in names or self._dying:
            return True
        rituals = sum(1 for n in names if n in RITUALS)
        flow = sum(1 for n in names if n in IMPULSES or n in (MANAMORPHOSE, TWINNED_VISION))
        reducers = sum(1 for c in gs.zones.battlefield if c.name in REDUCERS)
        if PAST_IN_FLAMES in names and rituals >= 2 and flow >= 1:
            return True
        # The usual line: a reducer in play, rituals and card flow in hand, and the
        # finisher is dug for on the way.
        if self._going or (reducers >= 1 and rituals >= 2 and flow >= 1):
            return True
        return gs.turn >= 5 and reducers >= 1 and rituals >= 2     # stop waiting

    def _cost(self, name, zone, reducers):
        return 0 if zone == "free" else max(1, BASE_COST[name] - reducers)

    def _go_off(self, gs, opponent, reducers, mana, storm):
        flashback = []                               # graveyard cards Past in Flames unlocked
        self._free = []                              # cast free this turn (Ral's -8)
        self._wished_pif = False
        # Decided before the card-flow spells are cast (they are cast first and would
        # no longer be counted); once going, keep going.
        self._going = False
        self._going = self._committed(gs, flashback)
        life = opponent.life if opponent is not None else 20
        moved = True
        while moved:
            moved = False
            sources = self._sources(gs, flashback)
            for name in ORDER:
                pick = next(((c, z) for c, z in sources if c.name == name), None)
                if pick is None:
                    continue
                card, zone = pick
                cost = self._cost(name, zone, reducers)
                if mana < cost:
                    continue
                if len(gs.zones.library) <= 6 and name not in RITUALS and name != MANAMORPHOSE:
                    continue                          # do not deck ourselves digging
                committed = self._committed(gs, flashback)
                if name in RITUALS and not committed and zone != "free":
                    continue                          # keep them for the turn it wins
                if name == PAST_IN_FLAMES and not (committed and sum(
                        1 for x in gs.zones.graveyard if x.name in RITUALS) >= 2):
                    continue                          # nothing worth replaying yet
                if name == HEX_MAGIC and (len(gs.zones.hand) < 2 or not committed):
                    continue
                if name == VALAKUT_AWAKENING and not committed:
                    continue
                if name in IMPULSES and not committed:
                    continue      # an impulse on an off turn exiles cards we then lose
                mana -= cost
                storm += 1
                if name in RITUALS:
                    mana += 3
                    self._going = True
                elif name == MANAMORPHOSE:
                    mana += 2
                if zone == "graveyard":
                    flashback = [x for x in flashback if x is not card]
                self._resolve(gs, card, zone)
                if name == PAST_IN_FLAMES:
                    flashback = [x for x in gs.zones.graveyard
                                 if x.name in BASE_COST and x.name != PAST_IN_FLAMES]
                reducers -= self._ral_trigger(gs, storm)
                moved = True
                break
            mana += self._land_from_exile(gs)
            if not moved:
                # Wish for Past in Flames (one is in the sideboard) when the chain has
                # stalled, the graveyard is worth replaying and it is not lethal yet.
                wish = next(((c, z) for c, z in self._sources(gs, flashback)
                             if c.name == WISH and z != "graveyard"), None)
                in_yard = [x for x in gs.zones.graveyard if x.name in RITUALS]
                if wish is not None and not self._wished_pif and len(in_yard) >= 2:
                    cost = (self._cost(WISH, wish[1], reducers)
                            + max(1, BASE_COST[PAST_IN_FLAMES] - reducers))
                    if mana >= cost and storm + 2 < life:
                        mana -= cost
                        storm += 2
                        self._wished_pif = True
                        self._resolve(gs, wish[0], wish[1])
                        gs._log("  Storm: Wish finds Past in Flames")
                        flashback = [x for x in gs.zones.graveyard
                                     if x.name in BASE_COST and x.name != PAST_IN_FLAMES]
                        moved = True

        # The finisher: Grapeshot, or Wish for it. Damage = spells before it + 1.
        sources = self._sources(gs, flashback)
        shot = next(((c, z) for c, z in sources if c.name == GRAPESHOT), None)
        wish = next(((c, z) for c, z in sources if c.name == WISH), None)
        grapeshot = max(1, BASE_COST[GRAPESHOT] - reducers)
        if shot is not None and mana >= self._cost(GRAPESHOT, shot[1], reducers):
            total, via, damage = self._cost(GRAPESHOT, shot[1], reducers), shot, storm + 1
        elif wish is not None and mana >= self._cost(WISH, wish[1], reducers) + grapeshot:
            total, via, damage = self._cost(WISH, wish[1], reducers) + grapeshot, wish, storm + 2
        else:
            self._spend(gs, mana)
            return
        expiring = via[1] in ("free", "graveyard") or any(
            c is via[0] and t <= gs.turn for c, t in self._playable)
        remaining = life - gs.damage_dealt
        # Not lethal: fire anyway for half of what is left (Grapeshot damage adds up over
        # turns), or when this copy is gone after this turn.
        if (damage < remaining and not self._dying and 2 * damage < remaining
                and not (expiring and damage >= 6)):
            self._spend(gs, mana)                    # not lethal: keep the finisher
            return
        self._resolve(gs, via[0], via[1])
        mana -= total
        gs.damage_dealt += damage
        gs._log(f"  Grapeshot: storm {damage - 1}, {damage} damage")
        self._spend(gs, mana)

    def _ral_trigger(self, gs, storm):
        """Ral, Monsoon Mage: on each instant or sorcery cast on our turn flip a coin; lose
        and he deals 1 damage to us, win and he may flip into Ral, Leyline Prodigy, who
        enters with 2 loyalty plus one for each instant and sorcery cast this turn. The
        pilot flips him only when that is 8 or more and uses -8 at once: exile the top
        eight, cast the instants and sorceries among them free this turn. Returns 1 when
        Ral left (his cost reduction is gone), else 0."""
        ral = next((c for c in gs.zones.battlefield if c.name == RAL), None)
        if ral is None:
            return 0
        if random.random() < 0.5:
            gs.life -= 1
            return 0
        if 2 + storm < 8:
            return 0
        # ponytail: the planeswalker is not kept (he would be at 0 loyalty after -8).
        gs.zones.battlefield[:] = [c for c in gs.zones.battlefield if c is not ral]
        gs.zones.graveyard.append(ral)
        found = 0
        for _ in range(8):
            if gs.zones.library:
                top = gs.zones.library.pop(0)
                gs.zones.exile.append(top)
                if top.name in BASE_COST:
                    self._free.append(top)
                    found += 1
        gs._log(f"  Storm: Ral flips, -8: {found} free spells")
        return 1

    # ------------------------------------------------------------------ helpers
    def _resolve(self, gs, card, zone):
        """Move the card and do what it does (mana is handled by the caller)."""
        if zone == "hand":
            gs.zones.hand.remove(card)
            gs.zones.graveyard.append(card)
        elif zone in ("exile", "free"):
            gs.zones.exile.remove(card)
            self._free = [c for c in getattr(self, "_free", []) if c is not card]
            self._playable = [(c, t) for c, t in self._playable if c is not card]
            gs.zones.graveyard.append(card)
        else:                                        # flashback: exiled afterwards
            gs.zones.graveyard.remove(card)
            gs.zones.exile.append(card)
        gs.noncreature_spells_this_turn += 1
        gs._log(f"  Storm: {card.name}" + ("" if zone == "hand" else f" (from {zone})"))
        name = card.name
        if name in IMPULSES:
            for _ in range(IMPULSES[name]):
                if gs.zones.library:
                    top = gs.zones.library.pop(0)
                    gs.zones.exile.append(top)
                    last = gs.turn if name == GLIMPSE_THE_IMPOSSIB else gs.turn + 1
                    self._playable.append((top, last))
        elif name == MANAMORPHOSE:
            gs.zones.draw(1)
        elif name == TWINNED_VISION:
            gs.zones.draw(1 if zone == "hand" else 2)
        elif name == VALAKUT_AWAKENING:
            # Bottom the lands and spare reducers, draw that many plus one.
            away = [c for c in gs.zones.hand if c.is_land() or c.name in REDUCERS]
            for c in away:
                gs.zones.hand.remove(c)
                gs.zones.library.append(c)
            gs.zones.draw(len(away) + 1)
        elif name == HEX_MAGIC:
            held = list(gs.zones.hand)
            for c in held:
                gs.zones.hand.remove(c)
                gs.zones.exile.append(c)
                self._playable.append((c, gs.turn + 1))
            gs.zones.draw(len(held))

    def _land_from_exile(self, gs):
        """Play a land an impulse spell exiled, if the land drop is free. Returns mana gained."""
        if gs.land_played:
            return 0
        for c, _t in list(self._playable):
            if c.is_land() and c in gs.zones.exile:
                gs.zones.exile.remove(c)
                self._playable = [(x, t) for x, t in self._playable if x is not c]
                gs.zones.hand.append(c)
                before = gs.mana_pool.total()
                gs.play_land(c)
                return max(0, gs.mana_pool.total() - before)
        return 0

    def _spend(self, gs, left):
        """Bring the engine's pool down to what the pilot's own count says is left."""
        pool = gs.mana_pool
        extra = pool.total() - max(0, left)
        for colour in ("C", "W", "U", "B", "G", "R", "flex"):
            if extra <= 0:
                break
            have = getattr(pool, colour, 0)
            take = min(have, extra)
            setattr(pool, colour, have - take)
            extra -= take

    def declare_attackers(self, gs, opponent):
        return []                                    # Ral is a 1/3; the deck wins with Grapeshot

    def respond_to_spell(self, gs, opponent, spell):
        return None                                  # rituals are not "responses"

    def end_step_actions(self, gs, opponent):
        pass

    def _play_land_if_able(self, gs):
        lands = [c for c in gs.zones.hand if c.is_land()]
        if not lands or gs.land_played:
            return
        gs.play_land(lands[0])
