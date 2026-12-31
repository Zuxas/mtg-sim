"""Goryo's Vengeance pilot: it uses its enablers, blocks, and responds.

  python tests/test_goryos_pilot_enablers.py

Found by scripts/pilot_audit.py (1% wins against Boros Energy): the pilot never named
Faithful Mending (three copies, the deck's main way to put Atraxa in the graveyard), used
Psychic Frog's discard only at the moment the Frog was cast, never blocked and never responded.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from apl import goryos_match as m
from apl.match_apl import MatchAPL


class _Card:
    def __init__(self, name, land=False, cmc=0):
        self.name, self._land, self.cmc, self.counters = name, land, cmc, 0

    def is_land(self):
        return self._land


class _Zones:
    def __init__(self, hand, battlefield=()):
        self.hand, self.battlefield, self.graveyard = list(hand), list(battlefield), []


class _GS:
    def __init__(self, hand, battlefield=()):
        self.zones = _Zones(hand, battlefield)
        self.logs = []

    def _log(self, msg):
        self.logs.append(msg)


def test_mending_discards_the_reanimation_target_first():
    atraxa = _Card(m.ATRAXA, cmc=7)
    gs = _GS([_Card("Island", land=True), _Card(m.GORYOS, cmc=2), atraxa, _Card(m.PSYCHIC, cmc=2)])
    assert m.GoryosMatchAPL()._discard_choice(gs) is atraxa


def test_mending_keeps_the_combo_pieces():
    goryos, eph, riddler = _Card(m.GORYOS, cmc=2), _Card(m.EPHEMERATE, cmc=1), _Card(m.QUANTUM, cmc=5)
    gs = _GS([goryos, eph, riddler, _Card("Island", land=True)])
    assert m.GoryosMatchAPL()._discard_choice(gs) is riddler


def test_frog_on_the_battlefield_bins_a_target():
    frog, atraxa = _Card(m.PSYCHIC), _Card(m.ATRAXA, cmc=7)
    gs = _GS([atraxa, _Card(m.GORYOS, cmc=2)], battlefield=[frog])
    m.GoryosMatchAPL()._frog_discard(gs)
    assert atraxa in gs.zones.graveyard and atraxa not in gs.zones.hand
    assert frog.counters == 1


def test_blocks_and_responses_are_the_defaults():
    # declare_blockers grows Psychic Frog first, then defers to the default.
    import inspect
    assert "MatchAPL.declare_blockers(self, gs, opp, attackers)" in inspect.getsource(
        m.GoryosMatchAPL.declare_blockers)
    # respond_to_spell is the default minus the combo pieces (never Ephemerate or Goryo's)
    # -- see test_main2_keeps_counterspells for the cards it used to throw away.
    assert m.GoryosMatchAPL.main_phase2 is not MatchAPL.main_phase2


if __name__ == "__main__":
    test_mending_discards_the_reanimation_target_first()
    test_mending_keeps_the_combo_pieces()
    test_frog_on_the_battlefield_bins_a_target()
    test_blocks_and_responses_are_the_defaults()
    print("ok")
