"""
apl/amulet_titan_match.py -- Amulet Titan in a match (Modern).

One pilot, not two. apl/amulet_titan.py is the rules-checked Amulet pilot
(land drops, bounce lands, Amulet untaps, Titan and Scapeshift paid for and
resolved, Pact paid at upkeep). This file used to be a second, older pilot
that added two mana for every bounce land every turn, put Primeval Titan
into play without paying, and resolved Scapeshift as free mana (#197); it
killed about three turns slower than the goldfish pilot against an
opponent that did nothing.

The match pilot now runs the goldfish pilot's turn inside the match loop
and re-reads the battlefield each turn, because in a match the opponent
can remove what the goldfish pilot assumes is still there.

Known gaps: it never blocks and plays no interaction (as before); the
Analyst loop can run the library out (the goldfish does not lose to that,
a match does).
"""
from data.card import Tag
from engine.keywords import KWTag
from apl.match_apl import MatchAPL
import apl.amulet_titan as g
from apl.amulet_titan import AmuletTitanAPL


class AmuletTitanMatchAPL(MatchAPL):
    name = "Amulet Titan"
    win_condition_damage = 20

    def __init__(self):
        self.inner = AmuletTitanAPL()
        self.inner.reset_game()
        self._last_turn = 0
        self._titan_attacked = False

    def keep(self, hand, mulligans, on_play):
        return self.inner.keep(hand, mulligans, on_play)

    def bottom(self, hand, n):
        return self.inner.bottom(hand, n)

    def _resync(self, gs):
        """Set the goldfish pilot's "is it out" flags from the real board."""
        names = [c.name for c in gs.zones.battlefield]
        i = self.inner
        i._amulets        = names.count(g.AMULET)
        i._spelunking_cnt = names.count(g.SPELUNKING)
        i._minstrel_up    = g.MINSTREL in names
        i._titan_on_bf    = g.TITAN in names
        i._analyst_on_bf  = g.ANALYST in names
        i._icetill_on_bf  = g.ICETILL in names
        i._gardens_on_bf  = g.GARDENS in names
        i._hanweir_on_bf  = g.HANWEIR in names
        i._mirror_on_bf   = g.MIRRORPOOL in names
        i._saga_on_bf     = g.SAGA in names
        i._vexing_on_bf   = g.VEXING in names
        i._lands_in_gy    = [c.name for c in gs.zones.graveyard if c.is_land()]

    def main_phase(self, gs):
        self.main_phase_match(gs, None)

    def main_phase_match(self, gs, opponent):
        # APL instances are reused across games.
        if gs.turn <= self._last_turn:
            self.inner.reset_game()
        self._last_turn = gs.turn
        self._titan_attacked = False
        self._resync(gs)
        # The match loop hands over a pool already filled at one mana a land
        # and does not untap land cards. The Amulet pilot taps its own lands
        # (a bounce land is two mana), so give it untapped lands and an empty
        # pool, as its own untap step would.
        for c in gs.zones.battlefield:
            if c.is_land():
                c.tapped = False
        pool = gs.mana_pool
        pool.W = pool.U = pool.B = pool.R = pool.G = pool.C = pool.flex = 0
        self.inner.upkeep(gs)                 # Pact payment, Saga chapters
        if gs.damage_dealt <= -900:           # could not pay for the Pact
            gs.life = -999
            return
        self.inner.reset_turn()
        self.inner._tap_all_lands_for_mana(gs)
        self.inner.main_phase(gs)

    def declare_attackers(self, gs, opponent):
        self.inner._update_construct_power(gs)
        atk = [c for c in gs.zones.battlefield
               if c.has(Tag.CREATURE) and not c.is_land()
               and (not getattr(c, "summoning_sickness", False)
                    or KWTag.HASTE in c.tags)     # Hanweir Battlements
               and not getattr(c, "tapped", False)]
        self._titan_attacked = any(c.name == g.TITAN for c in atk)
        return atk

    def main_phase2(self, gs):
        self._resync(gs)                      # combat may have killed Titan
        # Titan's attack trigger only if Titan was really declared: the loop
        # skips declare_attackers under a kicked Orim's Chant.
        self.inner._titan_attacked = self._titan_attacked
        self._titan_attacked = False
        if getattr(gs, 'cant_cast_spells', False):
            self._lands_only(gs)
            return
        self.inner.main_phase2(gs)

    def _lands_only(self, gs):
        """Orim's Chant: no spells this turn (the pilot moves many of its
        spells by hand, past the engine's cast check), but land drops and
        abilities stay: the Analyst loop and Analyst's own sacrifice. The
        inner pilot skips its spell branches (the loop's hunt, Scapeshift
        after the sacrifice) while gs.cant_cast_spells is set."""
        gs.resolved_by_pilot = g.RESOLVED_HERE
        for _ in range(10):                   # bounce lands hand one back
            if not self.inner._play_land(gs):
                break
        i = self.inner
        if i._check_analyst_loop_win(gs):
            return
        if i._analyst_on_bf and gs.mana_pool.total() >= 4:
            i._try_sacrifice_analyst(gs)

    def declare_blockers(self, gs, opp, attackers): return {}
    def respond_to_spell(self, gs, opponent, spell): return None
    def end_step_actions(self, gs, opponent): pass
