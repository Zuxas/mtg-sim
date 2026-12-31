"""
apl/ruby_storm_match.py -- Ruby Storm in a match (Modern).

The plan: put a cost reducer into play (Ruby Medallion, Ral), then in one turn chain
rituals, card-flow spells and Past in Flames, and finish with Grapeshot (from hand or
fetched with Wish) for the storm count.

The pilot before this one cast every spell it could every turn, rituals included, and
the Grapeshot whenever it was castable; it killed a do-nothing opponent on turn 15 and
won 0 games in 200 against Boros Energy. This one holds its rituals until the turn it
goes off.

Known gaps (ponytail): the chain is paid for and resolved here, not through the stack,
so none of it can be countered; mana is counted as a number, not by colour; Wish always
finds Grapeshot; Ral never flips; Artist's Talent and Valakut Awakening are not played;
a land exiled by an impulse spell is played only if the land drop is free.
"""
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
    PAST_IN_FLAMES: 4, WISH: 3, GRAPESHOT: 2,
}
PIF_FLASHBACK = 5
# What to cast first while going off: mana, then cards, then the graveyard.
ORDER = (DESPERATE_RITUAL, PYRETIC_RITUAL, MANAMORPHOSE, RECKLESS_IMPULSE, WRENNS_RESOLVE,
         GLIMPSE_THE_IMPOSSIB, TWINNED_VISION, PAST_IN_FLAMES, HEX_MAGIC)


class RubyStormMatchAPL(MatchAPL):
    WANTS_STORM = True          # the match loop moves gs.damage_dealt to the opponent's life
    name = "Ruby Storm"
    win_condition_damage = 20
    max_turns = 12

    def __init__(self):
        self._playable = []     # (card, last turn it may be played): exiled by an impulse spell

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

        if self._should_go_off(gs, opponent, reducers, mana):
            self._go_off(gs, opponent, reducers, mana, cast)
        else:
            self._dig(gs, reducers, mana)

    def _sources(self, gs, flashback):
        """Cards castable now: hand, impulse exile, and after Past in Flames the graveyard."""
        out = [(c, "hand") for c in gs.zones.hand if c.name in BASE_COST]
        out += [(c, "exile") for c, _t in self._playable
                if c in gs.zones.exile and c.name in BASE_COST]
        out += [(c, "graveyard") for c in flashback if c in gs.zones.graveyard]
        return out

    def _should_go_off(self, gs, opponent, reducers, mana):
        names = [c.name for c, _z in self._sources(gs, ())]
        rituals = sum(1 for n in names if n in RITUALS)
        finisher = GRAPESHOT in names or WISH in names or PAST_IN_FLAMES in names
        flow = sum(1 for n in names if n in IMPULSES or n in (MANAMORPHOSE, TWINNED_VISION))
        their_power = 0
        if opponent is not None:
            their_power = sum(safe_power(c) for c in opponent.zones.battlefield
                              if c.has(Tag.CREATURE) and not c.is_land())
        dying = their_power >= gs.life or gs.turn >= 6
        if reducers >= 1 and rituals >= 2 and (finisher or flow >= 2):
            return True                           # dig for the finisher mid-chain
        if reducers >= 2 and rituals >= 1 and finisher:
            return True
        return dying and rituals >= 1 and (finisher or reducers >= 1)

    def _dig(self, gs, reducers, mana):
        """Not going off: spend spare mana on card flow, keep the rituals."""
        for name in (RECKLESS_IMPULSE, WRENNS_RESOLVE, TWINNED_VISION):
            for c, zone in self._sources(gs, ()):
                cost = max(1, BASE_COST[name] - reducers)
                if c.name == name and mana >= cost:
                    mana -= cost
                    self._resolve(gs, c, zone)
        self._spend(gs, mana)

    def _go_off(self, gs, opponent, reducers, mana, storm):
        flashback = []                               # graveyard cards Past in Flames unlocked
        moved = True
        while moved:
            moved = False
            sources = self._sources(gs, flashback)
            for name in ORDER:
                pick = next(((c, z) for c, z in sources if c.name == name), None)
                if pick is None:
                    continue
                card, zone = pick
                cost = max(1, BASE_COST[name] - reducers)
                if mana < cost:
                    continue
                if name == PAST_IN_FLAMES and not any(
                        x.name in RITUALS for x in gs.zones.graveyard):
                    continue                          # nothing worth replaying yet
                if name == HEX_MAGIC and len(gs.zones.hand) < 3:
                    continue
                mana -= cost
                storm += 1
                if name in RITUALS:
                    mana += 3
                elif name == MANAMORPHOSE:
                    mana += 2
                if zone == "graveyard":
                    flashback = [x for x in flashback if x is not card]
                self._resolve(gs, card, zone)
                if name == PAST_IN_FLAMES:
                    flashback = [x for x in gs.zones.graveyard
                                 if x.name in BASE_COST and x.name != PAST_IN_FLAMES]
                moved = True
                break
            mana += self._land_from_exile(gs)

        # The finisher: Grapeshot, or Wish for it. Damage = spells before it + 1.
        names = {c.name: (c, z) for c, z in self._sources(gs, flashback)}
        grapeshot = max(1, BASE_COST[GRAPESHOT] - reducers)
        wish = max(1, BASE_COST[WISH] - reducers)
        life = opponent.life if opponent is not None else 20
        if GRAPESHOT in names and mana >= grapeshot:
            total, via = grapeshot, [names[GRAPESHOT]]
            damage = storm + 1
        elif WISH in names and mana >= wish + grapeshot:
            total, via = wish + grapeshot, [names[WISH]]
            damage = storm + 2
        else:
            self._spend(gs, mana)
            return
        if damage < life and gs.turn < 6:
            self._spend(gs, mana)                    # not lethal: keep the finisher
            return
        for card, zone in via:
            self._resolve(gs, card, zone)
        mana -= total
        gs.damage_dealt += damage
        gs._log(f"  Grapeshot: storm {damage - 1}, {damage} damage")
        self._spend(gs, mana)

    # ------------------------------------------------------------------ helpers
    def _resolve(self, gs, card, zone):
        """Move the card and do what it does (mana is handled by the caller)."""
        if zone == "hand":
            gs.zones.hand.remove(card)
            gs.zones.graveyard.append(card)
        elif zone == "exile":
            gs.zones.exile.remove(card)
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
