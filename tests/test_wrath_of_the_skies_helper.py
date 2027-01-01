"""MatchAPL.cast_wrath_of_the_skies: the shared way to cast the sideboard sweeper.

1. Against two one-drops it is cast for X = 1 with four lands and both die.
2. Against a single creature it is kept.
3. It is not cast when it would take as many of our permanents as of theirs.

Run: python tests/test_wrath_of_the_skies_helper.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from apl.esper_blink_match import EsperBlinkMatchAPL    # noqa: E402
from data.deck import load_deck_from_file               # noqa: E402
from engine.game_state import GameState                 # noqa: E402


def _setup(theirs, ours=()):
    with contextlib.redirect_stdout(io.StringIO()):
        main, side = load_deck_from_file("decks/esper_blink_modern.txt")
        other, _ = load_deck_from_file("decks/boros_energy_modern.txt")
    mine, opp_pool = list(main) + list(side), list(other)

    def take(pool, name):
        c = next(x for x in pool if x.name == name)
        pool.remove(c)
        return c

    gs = GameState(mainboard=[], on_play=True)
    opp = GameState(mainboard=[], on_play=False)
    for n in ("Plains", "Plains", "Godless Shrine", "Godless Shrine"):
        gs.zones.battlefield.append(take(mine, n))
    gs.zones.battlefield.extend(take(mine, n) for n in ours)
    wrath = take(mine, "Wrath of the Skies")
    gs.zones.hand.append(wrath)
    opp.zones.battlefield.extend(take(opp_pool, n) for n in theirs)
    with contextlib.redirect_stdout(io.StringIO()):
        gs.tap_lands()
        cast = EsperBlinkMatchAPL().cast_wrath_of_the_skies(gs, opp)
    return cast, gs, opp, wrath


def test_kills_two_one_drops():
    cast, gs, opp, wrath = _setup(["Guide of Souls", "Ocelot Pride"])
    assert cast and wrath not in gs.zones.hand
    assert not [c for c in opp.zones.battlefield if not c.is_land()]
    assert wrath.mana_cost == "{X}{W}{W}", wrath.mana_cost


def test_kept_against_one_creature():
    cast, gs, opp, wrath = _setup(["Guide of Souls"])
    assert not cast and wrath in gs.zones.hand


def test_kept_when_it_costs_us_as_much():
    cast, gs, opp, wrath = _setup(["Ajani, Nacatl Pariah", "Ajani, Nacatl Pariah"],     # two-drops
                                  ours=["Phelia, Exuberant Shepherd", "Phelia, Exuberant Shepherd"])
    assert not cast and wrath in gs.zones.hand


if __name__ == "__main__":
    test_kills_two_one_drops()
    test_kept_against_one_creature()
    test_kept_when_it_costs_us_as_much()
    print("ok")
