"""Earthbender Ascension: the basic it finds is tapped and is a landfall,
and from four quest counters on it pays out on every land.

It used to add a mana on the spot, find no land, and after its fourth
counter pay out once and start counting again.

Run: python tests/test_earthbender_ascension.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from data.card import Card, Tag
from engine.card_effects import on_landfall
from engine.game_state import GameState


def _forest():
    c = Card(name="Forest", mana_cost="", cmc=0, type_line="Basic Land - Forest")
    c.tags = {Tag.LAND}
    return c


def _game():
    with contextlib.redirect_stdout(io.StringIO()):
        gs = GameState([])
    ascension = Card(name="Earthbender Ascension", mana_cost="{2}{G}", cmc=3, type_line="Enchantment")
    bear = Card(name="Bear", mana_cost="{1}{G}", cmc=2, type_line="Creature - Bear",
                power="2", toughness="2")
    bear.tags = {Tag.CREATURE}
    gs.zones.library = [_forest() for _ in range(10)]
    return gs, ascension, bear


def test_entering_finds_a_tapped_basic_and_counts_it_as_a_landfall():
    from engine.card_handlers_verified import _earthbender_ascension_etb
    gs, ascension, bear = _game()
    gs.zones.battlefield = [ascension, bear]
    mana = gs.mana_pool.total()
    with contextlib.redirect_stdout(io.StringIO()):
        _earthbender_ascension_etb(gs, ascension)
    lands = [c for c in gs.zones.battlefield if c.is_land()]
    assert len(lands) == 1 and lands[0].tapped and len(gs.zones.library) == 9
    assert gs.mana_pool.total() == mana          # tapped: nothing to spend this turn
    assert ascension.counters == 1               # its own landfall saw the basic


def test_it_pays_out_on_every_land_from_the_fourth():
    gs, ascension, bear = _game()
    gs.zones.battlefield = [ascension, bear]
    grown = []
    with contextlib.redirect_stdout(io.StringIO()):
        for _ in range(6):
            on_landfall(gs)
            grown.append(bear.counters or 0)
    assert grown == [0, 0, 0, 1, 2, 3], grown
    assert ascension.counters == 6


if __name__ == "__main__":
    test_entering_finds_a_tapped_basic_and_counts_it_as_a_landfall()
    test_it_pays_out_on_every_land_from_the_fourth()
    print("test_earthbender_ascension: OK")
