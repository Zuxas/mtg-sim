"""
apl/azorius_chant_match.py -- Azorius Chant (Modern, post-ban; 3.8% of the December field).

A lock-and-control deck: Narset, Parter of Veils + Day's Undoing (the opponent ends up with
one card, we with seven), Teferi, Time Raveler, kicked Orim's Chant as a one-turn fog,
Wrath of the Skies, Solitude and cheap removal, with Counterspell and Spell Snare held up.
It wins slowly: Solitude, The Theorist's Illusion tokens, Snapcaster Mage.

There was no pilot for this deck.

Known gaps (ponytail): Orim's Chant is only ever the kicked fog on the opponent's turn
("can't cast spells" is not modelled, nor Isochron Scepter); Narset's static only matters
for Day's Undoing; Narset's -2 takes the first noncreature, nonland card of the top four;
Consult the Star Charts draws the top card; The Theorist's draw happens on our turn;
The Mind Stone, Sink into Stupor and Razorgrass
Ambush are not played; planeswalkers cannot be attacked; removal is resolved here after
gs.cast_spell (so it can be countered) with the engine handlers off.
"""
import random

from data.card import Tag
from apl.match_apl import MatchAPL
from engine.match_state import safe_power, has_ward

NARSET = "Narset, Parter of Veils"
TEFERI = "Teferi, Time Raveler"
JACE = "The Theorist, Jace Beleren"
DAYS = "Day's Undoing"
CHANT = "Orim's Chant"
WRATH = "Wrath of the Skies"
SOLITUDE = "Solitude"
PRISMATIC = "Prismatic Ending"
MARCH = "March of Otherworldly Light"
ERODE = "Erode"
CONSULT = "Consult the Star Charts"
SNAPCASTER = "Snapcaster Mage"
COUNTERSPELL = "Counterspell"
SPELL_SNARE = "Spell Snare"

RESOLVED_HERE = frozenset({NARSET, JACE, DAYS, CHANT, WRATH, PRISMATIC, MARCH, ERODE, CONSULT})
HOLD_UP = (COUNTERSPELL, CHANT, ERODE)


def _is_creature(c):
    return c.has(Tag.CREATURE) and not c.is_land()


def _worth_a_card(c):
    return safe_power(c) >= 2 or getattr(c, "cmc", 0) >= 1


class AzoriusChantMatchAPL(MatchAPL):
    name = "Azorius Chant"
    win_condition_damage = 20
    max_turns = 12

    def __init__(self):
        self._walker_turn = {}          # id(card) -> last turn its ability was used

    def keep(self, hand, mulligans, on_play):
        if len(hand) <= 4:
            return True
        lands = sum(1 for c in hand if c.is_land())
        return 2 <= lands <= 5 or mulligans >= 2

    def bottom(self, hand, n):
        lands = [c for c in hand if c.is_land()]
        spells = sorted([c for c in hand if not c.is_land()], key=lambda c: -getattr(c, "cmc", 0))
        return (lands[4:] + spells)[:n]

    def reserve_mana(self, gs, opponent):
        lands = sum(1 for c in gs.zones.battlefield if c.is_land())
        held = any(c.name in HOLD_UP for c in gs.zones.hand)
        quiet = len(self._their_creatures(opponent, targeted=False)) <= 1
        gs.mana_reserve = 2 if (held and lands >= 4 and quiet) else 0

    def main_phase(self, gs):
        self.main_phase_match(gs, None)

    def main_phase2(self, gs):
        """Nothing: the main phase casts what this deck wants; the rest is held."""

    # ------------------------------------------------------------------ helpers
    def _cast(self, gs, card):
        if not gs.mana_pool.can_cast(card.mana_cost, card.cmc):
            return False
        if not gs.cast_spell(card):
            return False
        return not getattr(gs, "last_cast_countered", False)

    def _cast_for(self, gs, card, cost, cmc):
        """Cast with the whole cost paid at once ({X}, kicker, converge), so the generic
        part cannot eat the coloured mana the spell needs."""
        old = card.mana_cost, card.cmc
        card.mana_cost, card.cmc = cost, cmc
        try:
            return self._cast(gs, card)
        finally:
            card.mana_cost, card.cmc = old

    def _their_creatures(self, opponent, targeted=True):
        if opponent is None:
            return []
        return [c for c in opponent.zones.battlefield
                if _is_creature(c) and not (targeted and has_ward(c))]

    def _best(self, creatures):
        pool = [c for c in creatures if _worth_a_card(c)]
        if not pool:
            return None
        return max(pool, key=lambda c: (getattr(c, "cmc", 0) >= 1, safe_power(c), getattr(c, "cmc", 0)))

    def _remove(self, gs, opponent, victim, why, exile=False):
        if victim not in opponent.zones.battlefield:
            return
        opponent.zones.battlefield.remove(victim)
        if getattr(victim, "cmc", 0) or victim.mana_cost:
            (opponent.zones.exile if exile else opponent.zones.graveyard).append(victim)
        gs._log(f"  {why}: {'exile' if exile else 'destroy'} {victim.name}")

    # ------------------------------------------------------------------ own turn
    def main_phase_match(self, gs, opponent):
        gs.resolved_by_pilot = RESOLVED_HERE
        lands = [c for c in gs.zones.hand if c.is_land()]
        if lands and not gs.land_played:
            gs.play_land(lands[0])
        self.reserve_mana(gs, opponent)
        gs.tap_lands()

        self._walkers(gs, opponent)
        self._wrath(gs, opponent)
        self._evoke_solitude(gs, opponent)
        self._spot_removal(gs, opponent, own_turn=True)
        for name in (TEFERI, NARSET, JACE):
            if any(c.name == name for c in gs.zones.battlefield):
                continue                              # legendary
            for c in list(gs.zones.hand):
                if c.name == name and self._cast(gs, c):
                    break
        if self._days_undoing(gs, opponent):
            return                                    # "If it's your turn, end the turn."
        for c in list(gs.zones.hand):
            if c.name == CONSULT and self._cast(gs, c):
                gs.zones.draw(1)
        for name in (SOLITUDE, SNAPCASTER):
            for c in list(gs.zones.hand):
                if c.name == name and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                    gs.cast_spell(c)                  # the engine handlers do their enters triggers

    def _walkers(self, gs, opponent):
        """One loyalty ability a turn each: Jace +1 (a 1/1 Illusion), Narset -2 (dig)."""
        for c in gs.zones.battlefield:
            if c.name not in (JACE, NARSET) or self._walker_turn.get(id(c)) == gs.turn:
                continue
            self._walker_turn[id(c)] = gs.turn
            if c.name == JACE:
                gs.zones.draw(1)          # ponytail: drawn on our turn, not in their draw step
                gs._make_token("Illusion Token", "1", "1", "Token Creature - Illusion")
            else:
                left = getattr(c, "_narset_loyalty", 5)
                if left < 2:
                    continue
                c._narset_loyalty = left - 2
                top = gs.zones.library[:4]
                pick = next((x for x in top if not x.is_land() and not _is_creature(x)), None)
                for x in top:
                    gs.zones.library.remove(x)
                    if x is pick:
                        gs.zones.hand.append(x)
                    else:
                        gs.zones.library.append(x)
                gs._log(f"  Narset -2: {pick.name if pick else 'nothing'}")

    def _wrath(self, gs, opponent):
        theirs = self._their_creatures(opponent, targeted=False)
        if not theirs or (len(theirs) < 2 and sum(safe_power(c) for c in theirs) < 4):
            return
        for c in list(gs.zones.hand):
            if c.name != WRATH:
                continue
            x = gs.mana_pool.total() - 2
            if x < 0:
                return
            hit = [t for t in opponent.zones.battlefield
                   if not t.is_land() and getattr(t, "cmc", 0) <= x
                   and (_is_creature(t) or t.has(Tag.ARTIFACT) or t.has(Tag.ENCHANTMENT))]
            dead = [t for t in hit if _is_creature(t)]
            if len(dead) < min(2, len(theirs)):
                return                                # not enough mana to matter yet
            if self._cast_for(gs, c, "{%d}{W}{W}" % x, x + 2):
                for t in hit:
                    self._remove(gs, opponent, t, f"Wrath of the Skies X={x}")
                for mine in [m for m in gs.zones.battlefield
                             if _is_creature(m) and getattr(m, "cmc", 0) <= x]:
                    gs.zones.battlefield.remove(mine)
                    if getattr(mine, "cmc", 0):
                        gs.zones.graveyard.append(mine)
            return

    def _evoke_solitude(self, gs, opponent):
        victim = self._best(self._their_creatures(opponent))
        if victim is None:
            return
        if safe_power(victim) < 3 and getattr(victim, "cmc", 0) < 3 and gs.life > 10:
            return
        solitude = next((c for c in gs.zones.hand if c.name == SOLITUDE), None)
        if solitude is None or gs.mana_pool.can_cast(solitude.mana_cost, solitude.cmc):
            return                                    # hard-cast it instead
        white = [c for c in gs.zones.hand if c is not solitude and not c.is_land()
                 and "W" in (c.mana_cost or "")]
        if not white:
            return
        order = {PRISMATIC: 0, MARCH: 1, CHANT: 2, SOLITUDE: 3, ERODE: 4, WRATH: 5, TEFERI: 6}
        pitch = min(white, key=lambda c: order.get(c.name, 3))
        gs.zones.hand.remove(solitude)
        gs.zones.hand.remove(pitch)
        gs.zones.exile.append(pitch)
        gs.zones.graveyard.append(solitude)           # evoked: sacrificed
        opponent.life += safe_power(victim)
        self._remove(gs, opponent, victim, f"Solitude (pitch {pitch.name})", exile=True)

    def _spot_removal(self, gs, opponent, own_turn):
        for c in list(gs.zones.hand):
            victim = self._best(self._their_creatures(opponent))
            if victim is None:
                return
            mv = int(getattr(victim, "cmc", 0) or 0)
            if c.name == ERODE:
                if self._cast(gs, c):
                    self._remove(gs, opponent, victim, ERODE)
                    basic = next((x for x in opponent.zones.library
                                  if x.is_land() and "basic" in (x.type_line or "").lower()), None)
                    if basic is not None:             # its controller may fetch a basic, tapped
                        opponent.zones.library.remove(basic)
                        basic.tapped = True
                        opponent.zones.battlefield.append(basic)
            elif c.name == PRISMATIC and own_turn and mv <= 2:
                extra = max(0, mv - 1)                # converge: one colour per mana spent
                # ponytail: the second colour is not checked, only the mana
                if self._cast_for(gs, c, "{%d}{W}" % extra if extra else "{W}", 1 + extra):
                    self._remove(gs, opponent, victim, PRISMATIC, exile=True)
            elif c.name == MARCH:
                if self._cast_for(gs, c, "{%d}{W}" % mv if mv else "{W}", mv + 1):
                    self._remove(gs, opponent, victim, MARCH, exile=True)

    def _days_undoing(self, gs, opponent):
        """With Narset out: both players shuffle hand and graveyard into the library; we draw
        seven, the opponent may draw only one card this turn."""
        if opponent is None or not any(c.name == NARSET for c in gs.zones.battlefield):
            return False
        if len(opponent.zones.hand) < 2:
            return False
        for c in list(gs.zones.hand):
            if c.name == DAYS and self._cast(gs, c):
                if c in gs.zones.graveyard:
                    gs.zones.graveyard.remove(c)
                    gs.zones.exile.append(c)          # the turn ends with it on the stack: exiled
                for side, draws in ((gs, 7), (opponent, 1)):
                    side.zones.library.extend(side.zones.hand)
                    side.zones.library.extend(side.zones.graveyard)
                    del side.zones.hand[:]
                    del side.zones.graveyard[:]
                    random.shuffle(side.zones.library)
                    side.zones.draw(draws)
                gs._log("  Day's Undoing with Narset: we draw seven, they draw one")
                return True
        return False

    # ------------------------------------------------------------------ their turn
    def pre_combat_instant(self, gs, opponent):
        """Before their attack: kill the best attacker with Erode, or fog with a kicked
        Orim's Chant ('creatures can't attack this turn')."""
        ready = [c for c in self._their_creatures(opponent, targeted=False)
                 if not getattr(c, "summoning_sickness", False)]
        incoming = sum(safe_power(c) for c in ready)
        if incoming <= 0:
            return
        gs.resolved_by_pilot = RESOLVED_HERE
        self._spot_removal(gs, opponent, own_turn=False)
        ready = [c for c in ready if c in opponent.zones.battlefield]
        incoming = sum(safe_power(c) for c in ready)
        if incoming < 4 and incoming < gs.life:
            return
        for c in list(gs.zones.hand):
            if c.name == CHANT:
                if self._cast_for(gs, c, "{W}{W}", 2):   # with the kicker
                    # ponytail: "can't attack this turn" is done with summoning sickness,
                    # which their next untap step clears.
                    for t in ready:
                        t.summoning_sickness = True
                    gs._log(f"  Orim's Chant (kicked): no attack this turn ({incoming} damage stopped)")
                return

    def declare_attackers(self, gs, opponent):
        ready = [c for c in gs.zones.battlefield
                 if _is_creature(c) and not getattr(c, "summoning_sickness", False)
                 and not getattr(c, "tapped", False)]
        return self.safe_attackers(gs, opponent, ready)

    def respond_to_spell(self, gs, opponent, spell):
        return None                                   # Counterspell and Spell Snare: the counter step

    def end_step_actions(self, gs, opponent):
        pass
