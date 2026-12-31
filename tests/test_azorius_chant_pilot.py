"""Azorius Chant pilot.

1. Wrath of the Skies is paid as one cost ({X}{W}{W}): with two Plains and two Islands,
   X = 2 is cast and destroys the creatures of mana value 2 or less. (Paying {X} first
   used to spend the white mana, so the spell stayed in hand.)
2. Day's Undoing with Narset out: we draw seven, the opponent draws one.

Run: python tests/test_azorius_chant_pilot.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from apl import azorius_chant_match as m            # noqa: E402
from data.deck import load_deck_from_file           # noqa: E402
from engine.game_state import GameState             # noqa: E402

DECK = "decks/azorius_chant_postban_modern.txt"
ENERGY = "decks/boros_energy_postban_modern.txt"


def _setup():
    with contextlib.redirect_stdout(io.StringIO()):
        main, _sb = load_deck_from_file(DECK)
        other, _sb2 = load_deck_from_file(ENERGY)
    pools = {"a": list(main), "b": list(other)}

    def take(name, side="a"):
        c = next(x for x in pools[side] if x.name == name)
        pools[side].remove(c)
        return c

    gs = GameState(mainboard=[], on_play=True)
    opp = GameState(mainboard=[], on_play=False)
    for name in ("Plains", "Plains", "Island", "Island"):
        gs.zones.battlefield.append(take(name))
    return gs, opp, take


def test_wrath_is_paid_as_one_cost():
    gs, opp, take = _setup()
    wrath = take(m.WRATH)
    gs.zones.hand.append(wrath)
    for name in ("Guide of Souls", "Ocelot Pride"):
        opp.zones.battlefield.append(take(name, "b"))
    pilot = m.AzoriusChantMatchAPL()
    gs.resolved_by_pilot = m.RESOLVED_HERE
    with contextlib.redirect_stdout(io.StringIO()):
        gs.tap_lands()
        pilot._wrath(gs, opp)
    assert wrath not in gs.zones.hand, "Wrath stayed in hand"
    assert not [c for c in opp.zones.battlefield if not c.is_land()], [c.name for c in opp.zones.battlefield]
    assert (wrath.mana_cost, int(wrath.cmc)) == ("{X}{W}{W}", 2), (wrath.mana_cost, wrath.cmc)


def test_days_undoing_with_narset():
    gs, opp, take = _setup()
    gs.zones.battlefield.append(take(m.NARSET))
    gs.zones.hand.append(take(m.DAYS))
    gs.zones.library.extend(take(n) for n in [m.SOLITUDE] * 4 + [m.TEFERI] * 4)
    opp.zones.hand.extend(take(n, "b") for n in ("Guide of Souls", "Ocelot Pride", "Mountain"))
    opp.zones.library.extend(take("Plains", "b") for _ in range(2))
    pilot = m.AzoriusChantMatchAPL()
    gs.resolved_by_pilot = m.RESOLVED_HERE
    with contextlib.redirect_stdout(io.StringIO()):
        gs.tap_lands()
        assert pilot._days_undoing(gs, opp)
    assert len(gs.zones.hand) == 7, len(gs.zones.hand)
    assert len(opp.zones.hand) == 1, len(opp.zones.hand)


if __name__ == "__main__":
    test_wrath_is_paid_as_one_cost()
    test_days_undoing_with_narset()
    print("ok")
