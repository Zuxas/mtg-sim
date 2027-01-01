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

Known gaps: it plays no interaction of its own (blocking is the MatchAPL
default); the Analyst loop can run the library out (the goldfish does not lose to that,
a match does).
"""
from data.card import Tag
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
        return [c for c in gs.zones.battlefield
                if c.has(Tag.CREATURE) and not c.is_land()
                and not getattr(c, "summoning_sickness", False)
                and not getattr(c, "tapped", False)]

    def main_phase2(self, gs):
        self._resync(gs)                      # combat may have killed Titan
        self.inner.main_phase2(gs)

    # Blocks and responses are the MatchAPL defaults: take a free block, chump only to
    # survive, otherwise race. The pilot used to refuse every block.
    def end_step_actions(self, gs, opponent): pass
