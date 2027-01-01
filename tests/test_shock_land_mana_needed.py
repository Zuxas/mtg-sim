"""Does one more mana matter this turn? (GameState._one_more_mana_matters)

The answer decides whether a fetch finds an untapped land and whether a shock land costs
2 life. It used to be "is there a card costing pool + 1 or less", asked before the lands
were tapped, so only one-drops counted.

Run: python tests/test_shock_land_mana_needed.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from data.deck import load_deck_from_file           # noqa: E402
from engine.game_state import GameState             # noqa: E402

DECK = "decks/goryos_vengeance_modern.txt"


def _state(lands, hand):
    with contextlib.redirect_stdout(io.StringIO()):
        main, _sb = load_deck_from_file(DECK)
    pool = list(main)

    def take(name):
        c = next(x for x in pool if x.name == name)
        pool.remove(c)
        return c

    gs = GameState(mainboard=[], on_play=True)
    gs.zones.battlefield.extend(take(n) for n in lands)
    gs.zones.hand.extend(take(n) for n in hand)
    new = take("Godless Shrine")
    return gs, new


def test_three_drop_on_turn_three_needs_it():
    gs, new = _state(["Plains", "Swamp"], ["Teferi, Time Raveler"])
    assert gs._one_more_mana_matters(new)


def test_one_drop_with_two_lands_does_not():
    gs, new = _state(["Plains", "Swamp"], ["Ephemerate"])
    assert not gs._one_more_mana_matters(new)          # two lands already cast it


def test_two_cards_that_add_up_need_it():
    gs, new = _state(["Plains", "Swamp"], ["Ephemerate", "Faithful Mending"])
    assert gs._one_more_mana_matters(new)              # 1 + 2 = 3


def test_nothing_to_cast_does_not():
    gs, new = _state(["Plains"], ["Atraxa, Grand Unifier"])
    assert not gs._one_more_mana_matters(new)


if __name__ == "__main__":
    test_three_drop_on_turn_three_needs_it()
    test_one_drop_with_two_lands_does_not()
    test_two_cards_that_add_up_need_it()
    test_nothing_to_cast_does_not()
    print("ok")
