"""Rules the Izzet Prowess match pilot got wrong (found by calibration against recorded results).

  python tests/test_prowess_pilot_rules.py

1. Dragon's Rage Channeler has no prowess (oracle: surveil 1 on a noncreature cast; delirium
   +2/+2 and flying). The pilot gave it +1/+1 for every spell.
2. Violent Urge does not draw a card (oracle: +1/+0 and first strike; double strike with
   delirium). The pilot drew one, and counted the drawn card as one more prowess trigger.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from apl import izzet_prowess_match as m


class _Card:
    def __init__(self, name, land=False):
        self.name, self.counters, self._land = name, 0, land
        self.type_line = "Land" if land else "Creature"

    def is_land(self):
        return self._land


class _Zones:
    def __init__(self, battlefield):
        self.battlefield, self.library, self.graveyard, self.hand = battlefield, [], [], []


class _GS:
    def __init__(self, battlefield):
        self.zones = _Zones(battlefield)


def test_drc_gets_no_prowess_bonus():
    drc, spear, bird = _Card(m.DRC), _Card(m.SWIFTSPEAR), _Card(m.SLICKSHOT)
    pilot = m.IzzetProwessMatchAPL()
    pilot._trigger_prowess(_GS([drc, spear, bird, _Card("Mountain", land=True)]), m.BOLT)
    assert drc.counters == 0, "Dragon's Rage Channeler does not have prowess"
    assert spear.counters == 1
    assert bird.counters == m.SLICKSHOT_BOOST


def test_violent_urge_is_not_counted_as_a_cantrip():
    pilot = m.IzzetProwessMatchAPL()
    gs = _GS([])
    gs.zones.hand = [_Card(m.VIOLENT)]

    class _Pool:
        def total(self):
            return 1
    gs.mana_pool = _Pool()
    for c in gs.zones.hand:
        c.cmc = 1
    assert pilot._count_noncreature_fuel(gs) == 1, "one Violent Urge is one spell, not two"


if __name__ == "__main__":
    test_drc_gets_no_prowess_bonus()
    test_violent_urge_is_not_counted_as_a_cantrip()
    print("ok")
