"""Esper Blink pilot: rules and plays it got wrong.

  python tests/test_esper_blink_pilot_rules.py

1. An evoked Solitude is sacrificed. The pilot left it on the battlefield as a free 3/2
   lifelink creature.
2. It blocks with everything, through the MatchAPL default. It blocked with Solitude only.
3. Overlord of the Balemurk's trigger is the engine handler's job. The pilot ran it a second
   time (mill eight, return two) and milled the opponent, which the card does not do.
4. Overlord is cast for its impending cost and Quantum Riddler for warp when the full cost is
   out of reach (oracle: Impending 5 - {1}{B}; Warp {1}{U}).
5. With a second white card to pitch, Ephemerate is kept and cast on the evoked Solitude:
   Solitude stays, a second creature is exiled, and the rebound is remembered. The pilot
   pitched the Ephemerate.
6. It does not attack a 2/2 into a 3/3. It attacked with everything every turn.
"""
import inspect
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from apl import esper_blink_match as m
from apl.match_apl import MatchAPL
from data.card import Tag


class _Card:
    def __init__(self, name, cost="", power=0, creature=True):
        self.name, self.mana_cost, self._power, self._creature = name, cost, power, creature
        self.power, self.toughness = str(power), "2"

    def is_land(self):
        return False

    def has(self, tag):
        return self._creature if tag == Tag.CREATURE else False


class _Pool:
    def __init__(self, n):
        self.n = n

    def can_pay(self, cost, n):
        return self.n >= n

    def pay(self, cost, n):
        self.n -= n


class _Zones:
    def __init__(self, hand=(), battlefield=()):
        self.hand, self.battlefield, self.exile, self.graveyard = list(hand), list(battlefield), [], []


class _GS:
    def __init__(self, hand=(), battlefield=()):
        self.zones, self.turn, self.life, self.logs = _Zones(hand, battlefield), 3, 20, []

    def _log(self, msg):
        self.logs.append(msg)


def test_evoked_solitude_is_sacrificed():
    solitude, pitch = _Card(m.SOLITUDE, "{3}{W}{W}", 3), _Card(m.EPHEMERATE, "{W}", creature=False)
    me = _GS(hand=[solitude, pitch])
    threat = _Card("Ajani, Nacatl Pariah", "{1}{W}", 2)
    opp = _GS(battlefield=[threat])
    m.EsperBlinkMatchAPL()._try_solitude_pitch(me, opp)
    assert threat in opp.zones.exile, "a two-power creature is worth an evoke"
    assert solitude in me.zones.graveyard and solitude not in me.zones.battlefield
    assert pitch in me.zones.exile


def test_ephemerate_keeps_the_evoked_solitude():
    solitude = _Card(m.SOLITUDE, "{3}{W}{W}", 3)
    eph = _Card(m.EPHEMERATE, "{W}", creature=False)
    spare = _Card(m.FLICKERWISP, "{1}{W}{W}", 3)
    me = _GS(hand=[solitude, eph, spare])
    me.mana_pool = _Pool(1)
    first, second = _Card("Ajani, Nacatl Pariah", "{1}{W}", 2), _Card("Guide of Souls", "{W}", 1)
    first.cmc, second.cmc = 2, 1
    opp = _GS(battlefield=[first, second])
    pilot = m.EsperBlinkMatchAPL()
    pilot._try_solitude_pitch(me, opp)
    assert spare in me.zones.exile and eph in me.zones.exile, "pitch the spare, cast Ephemerate"
    assert solitude in me.zones.battlefield and solitude not in me.zones.graveyard
    assert first in opp.zones.exile and second in opp.zones.exile
    assert pilot._eph_rebound and me.mana_pool.n == 0


def test_no_attack_into_a_bigger_blocker():
    bear = _Card("Emperor of Bones", "{1}{B}", 2)
    wall = _Card("Big Blocker", "{2}{G}", 3)
    wall.toughness = "3"
    me, opp = _GS(battlefield=[bear]), _GS(battlefield=[wall])
    pilot = m.EsperBlinkMatchAPL()
    assert pilot._attacks_worth_making(me, opp, [bear]) == []
    assert pilot._attacks_worth_making(me, _GS(), [bear]) == [bear], "empty board: attack"
    opp.life = 2
    assert pilot._attacks_worth_making(me, opp, [bear]) == [bear], "lethal: attack"


def test_blocks_are_the_default():
    assert m.EsperBlinkMatchAPL.declare_blockers is MatchAPL.declare_blockers


def test_overlord_trigger_is_not_run_by_the_pilot():
    src = inspect.getsource(m.EsperBlinkMatchAPL.main_phase_match)
    assert "self._overlord_etb(" not in src


def test_cheap_modes_are_used():
    src = inspect.getsource(m.EsperBlinkMatchAPL.main_phase_match)
    assert "cast_spell_impending" in src and "cast_spell_warp" in src


if __name__ == "__main__":
    test_evoked_solitude_is_sacrificed()
    test_ephemerate_keeps_the_evoked_solitude()
    test_no_attack_into_a_bigger_blocker()
    test_blocks_are_the_default()
    test_overlord_trigger_is_not_run_by_the_pilot()
    test_cheap_modes_are_used()
    print("ok")
