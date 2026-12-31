"""
apl/living_end_postban_match.py -- Living End after the 2026-11-30 bans (Modern).

The list changed with the format: Shardless Agent is the only cascade spell, the
graveyard is filled by landcyclers (Troll of Khazad-dum, Generous Ent), evoked
Wistfulness, Seasoned Cryomancer, Formidable Speaker and Overlord of the Balemurk, and
Halo Forager can cast Living End again from the graveyard. The older pilot
(apl/living_end_match.py) was written for a different list: with this one it held
Shardless Agent for two turns with three lands and never cycled a Troll.

Plan: fill the graveyard on turns 1-2, cast Shardless Agent on turn 3 (cascade always
finds Living End: it is the only nonland card in the list that costs less than three),
attack with what comes back.

Known gaps (ponytail): Living End is resolved here, not through the stack (the opponent's
counterspells and Chalice are asked first); returned creatures' enters triggers are not run; Superior Spider-Man, Disciple
of Freyalise, the channel abilities and Sink into Stupor are not played; Wistfulness is
always evoked with blue (draw two, discard one); hybrid mana is paid as generic.
"""
from data.card import Tag
from apl.match_apl import MatchAPL
from engine.match_state import safe_power

AGENT = "Shardless Agent"
LIVING_END = "Living End"
FORAGER = "Halo Forager"
TROLL = "Troll of Khazad-d\u00fbm"
ENT = "Generous Ent"
WISTFULNESS = "Wistfulness"
CRYOMANCER = "Seasoned Cryomancer"
SPEAKER = "Formidable Speaker"
OVERLORD = "Overlord of the Balemurk"
ENDURANCE = "Endurance"
SUBTLETY = "Subtlety"

LANDCYCLERS = {TROLL: "swamp", ENT: "forest"}        # landcycling {1}: basic land type found
ENABLERS = (TROLL, ENT, WISTFULNESS, CRYOMANCER, SPEAKER, OVERLORD)


def _is_creature(c):
    return c.has(Tag.CREATURE) and not c.is_land()


class LivingEndPostbanMatchAPL(MatchAPL):
    name = "Living End"
    win_condition_damage = 20
    max_turns = 12

    def keep(self, hand, mulligans, on_play):
        if len(hand) <= 4:
            return True
        lands = sum(1 for c in hand if c.is_land())
        names = [c.name for c in hand]
        cyclers = sum(1 for n in names if n in LANDCYCLERS)
        if lands + cyclers < 2 or lands > 4:
            return False
        if AGENT in names or FORAGER in names:
            return True
        return sum(1 for n in names if n in ENABLERS) >= 2 or mulligans >= 1

    def bottom(self, hand, n):
        lands = [c for c in hand if c.is_land()]
        spells = sorted([c for c in hand if not c.is_land()],
                        key=lambda c: (c.name == AGENT, c.name in ENABLERS))
        return (lands[3:] + spells)[:n]

    def main_phase(self, gs):
        self.main_phase_match(gs, None)

    def main_phase2(self, gs):
        """Nothing: the main phase casts what this deck wants."""

    # ------------------------------------------------------------------ the turn
    def main_phase_match(self, gs, opponent):
        lands = [c for c in gs.zones.hand if c.is_land()]
        if lands and not gs.land_played:
            gs.play_land(lands[0])
        gs.tap_lands()

        if self._worth_it(gs, opponent):
            if not self._cascade(gs, opponent):
                self._forager(gs, opponent)
        self._fill_graveyard(gs)
        if self._worth_it(gs, opponent):             # the fillers may have made it worth it
            if not self._cascade(gs, opponent):
                self._forager(gs, opponent)
        self._bodies(gs)

    def _yard_power(self, gs):
        return sum(safe_power(c) for c in gs.zones.graveyard if _is_creature(c))

    def _worth_it(self, gs, opponent):
        """Living End now? Our graveyard must come back bigger than what we give up and
        than what the opponent gets back."""
        mine = self._yard_power(gs)
        if mine < 8 and not (gs.turn >= 4 and mine >= 5):
            return False
        ours_lost = sum(safe_power(c) for c in gs.zones.battlefield if _is_creature(c))
        theirs_back = self._yard_power(opponent) if opponent is not None else 0
        theirs_lost = (sum(safe_power(c) for c in opponent.zones.battlefield if _is_creature(c))
                       if opponent is not None else 0)
        return mine - ours_lost > theirs_back - theirs_lost

    def _cascade(self, gs, opponent):
        for c in list(gs.zones.hand):
            if c.name == AGENT and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                # Cascade is a cast trigger: Living End resolves before the Agent does.
                copy = next((x for x in gs.zones.library if x.name == LIVING_END), None)
                if copy is None:
                    return False
                keep = gs.resolved_by_pilot
                gs.resolved_by_pilot = frozenset(keep) | {AGENT}
                try:
                    cast = gs.cast_spell(c)
                finally:
                    gs.resolved_by_pilot = keep
                if not cast or getattr(gs, "last_cast_countered", False):
                    return True                       # the Agent was countered; the turn is spent
                agent_in_play = c in gs.zones.battlefield
                if agent_in_play:
                    gs.zones.battlefield.remove(c)    # not in play yet when Living End resolves
                gs.zones.library.remove(copy)
                if not self._countered(gs, opponent, copy):
                    self._living_end(gs, opponent)
                gs.zones.graveyard.append(copy)
                if agent_in_play:
                    gs.zones.battlefield.append(c)
                return True
        return False

    def _forager(self, gs, opponent):
        """Halo Forager with X = 0: cast Living End from a graveyard free; it is then exiled."""
        copy = next((x for x in gs.zones.graveyard if x.name == LIVING_END), None)
        if copy is None:
            return False
        for c in list(gs.zones.hand):
            if c.name == FORAGER and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                keep_set = gs.resolved_by_pilot
                gs.resolved_by_pilot = frozenset(keep_set) | {FORAGER}   # its trigger is resolved here
                try:
                    cast = gs.cast_spell(c)
                finally:
                    gs.resolved_by_pilot = keep_set
                if not cast or getattr(gs, "last_cast_countered", False):
                    return True
                if copy not in gs.zones.graveyard:
                    return True
                gs.zones.graveyard.remove(copy)
                gs.zones.exile.append(copy)
                if not self._countered(gs, opponent, copy):
                    self._living_end(gs, opponent, keep=c)
                return True
        return False

    def _countered(self, gs, opponent, copy):
        """Living End is cast (by cascade or by Halo Forager): the opponent gets the
        usual chance to counter it -- Counterspell, Force of Negation, a Chalice on zero."""
        opp_apl = getattr(gs, "_match_opp_apl", None)
        if opponent is None or opp_apl is None:
            return False
        from engine.counter_resolver import try_counter_spell
        if try_counter_spell(opp_apl, opponent, gs, copy):
            gs._log("  [COUNTERED] Living End")
            return True
        return False

    def _living_end(self, gs, opponent, keep=None):
        """Each player exiles the creature cards in their graveyard, sacrifices their
        creatures, then puts the exiled cards onto the battlefield."""
        for side in (gs, opponent):
            if side is None:
                continue
            back = [c for c in side.zones.graveyard if _is_creature(c)]
            gone = [c for c in side.zones.battlefield if _is_creature(c) and c is not keep]
            for c in back:
                side.zones.graveyard.remove(c)
            for c in gone:
                side.zones.battlefield.remove(c)
                if getattr(c, "cmc", 0) or c.mana_cost:        # a token just leaves
                    side.zones.graveyard.append(c)
            for c in back:
                c.summoning_sickness = True
                c.turn_entered = side.turn
                c.tapped = False
                side.zones.battlefield.append(c)
        gs._log(f"  Living End: {sum(1 for c in gs.zones.battlefield if _is_creature(c))} creatures return")

    def _discard(self, gs, n):
        """Discard for value: the biggest creatures first, then a Living End stuck in hand."""
        for _ in range(n):
            hand = [c for c in gs.zones.hand if c.name != AGENT]
            creatures = [c for c in hand if _is_creature(c) and c.name != FORAGER]
            stuck = next((c for c in hand if c.name == LIVING_END), None)
            forager = any(c.name == FORAGER for c in gs.zones.hand)
            if stuck is not None and forager:
                pick = stuck                     # Halo Forager casts it from the graveyard
            else:
                pick = (max(creatures, key=safe_power) if creatures else stuck
                        or next((c for c in hand if c.is_land()), None))
            if pick is None:
                return
            gs.zones.hand.remove(pick)
            gs.zones.graveyard.append(pick)
            gs._log(f"  Living End deck: discard {pick.name}")

    def _fill_graveyard(self, gs):
        acted = True
        while acted:
            acted = False
            for c in list(gs.zones.hand):
                if c.name in LANDCYCLERS and gs.mana_pool.can_pay("{1}", 1):
                    gs.mana_pool.pay("{1}", 1)
                    gs.zones.hand.remove(c)
                    gs.zones.graveyard.append(c)
                    kind = LANDCYCLERS[c.name]
                    land = next((x for x in gs.zones.library
                                 if x.is_land() and kind in (x.type_line or "").lower()), None)
                    if land is not None:
                        gs.zones.library.remove(land)
                        gs.zones.hand.append(land)
                    gs._log(f"  {c.name}: {kind}cycling")
                    acted = True
                elif c.name == WISTFULNESS and gs.mana_pool.can_pay("{2}", 2):
                    gs.mana_pool.pay("{2}", 2)       # evoke {G/U}{G/U}; sacrificed on entering
                    gs.zones.hand.remove(c)
                    gs.zones.graveyard.append(c)
                    gs.zones.draw(2)
                    self._discard(gs, 1)
                    gs._log("  Wistfulness: evoke, draw two, discard one")
                    acted = True
                elif c.name == OVERLORD and gs.cast_spell_impending(c):
                    acted = True                     # the engine handler mills four, returns a creature
                elif c.name == SPEAKER and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                    keep = gs.resolved_by_pilot
                    gs.resolved_by_pilot = frozenset(keep) | {SPEAKER}
                    try:
                        cast = gs.cast_spell(c)
                    finally:
                        gs.resolved_by_pilot = keep
                    if cast and not getattr(gs, "last_cast_countered", False):
                        before = len(gs.zones.graveyard)
                        self._discard(gs, 1)
                        if len(gs.zones.graveyard) > before:
                            want = AGENT if not any(x.name == AGENT for x in gs.zones.hand) else None
                            pool = [x for x in gs.zones.library if _is_creature(x)]
                            found = (next((x for x in pool if x.name == want), None)
                                     or (max(pool, key=safe_power) if pool else None))
                            if found is not None:
                                gs.zones.library.remove(found)
                                gs.zones.hand.append(found)
                    acted = True
                elif c.name == CRYOMANCER and gs.mana_pool.can_cast(c.mana_cost, c.cmc):
                    keep = gs.resolved_by_pilot
                    gs.resolved_by_pilot = frozenset(keep) | {CRYOMANCER}
                    try:
                        cast = gs.cast_spell(c)
                    finally:
                        gs.resolved_by_pilot = keep
                    if cast and not getattr(gs, "last_cast_countered", False):
                        gs.zones.draw(2)
                        self._discard(gs, 2)
                    acted = True
                if acted:
                    break

    def _bodies(self, gs):
        """Spare mana: creatures at full cost, cheapest first (never the cascade spell)."""
        while True:
            cards = [c for c in gs.zones.hand if _is_creature(c) and c.name not in (AGENT, FORAGER)
                     and gs.mana_pool.can_cast(c.mana_cost, c.cmc)]
            if not cards:
                return
            c = min(cards, key=lambda x: x.cmc)
            keep = gs.resolved_by_pilot
            gs.resolved_by_pilot = frozenset(keep) | {ENDURANCE, SUBTLETY}   # no enters trigger here
            try:
                if not gs.cast_spell(c):
                    return
            finally:
                gs.resolved_by_pilot = keep

    def declare_attackers(self, gs, opponent):
        return [c for c in gs.zones.battlefield
                if _is_creature(c) and not getattr(c, "summoning_sickness", False)
                and not getattr(c, "tapped", False)]

    def respond_to_spell(self, gs, opponent, spell):
        return None                                  # Force of Negation and Subtlety: the counter step

    def end_step_actions(self, gs, opponent):
        pass
