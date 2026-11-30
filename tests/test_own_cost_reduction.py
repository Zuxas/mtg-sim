"""A spell's own "costs {X} less" is applied when it is cast.

The discounts in engine.game_state._COST_REDUCTIONS (Hearth Elemental,
Eddymurk Crab, Sunderflock, affinity) were worked out and then dropped: the
pool read the printed cost. Hearth Elemental cost six mana with six
instants in the graveyard.

Run: python tests/test_own_cost_reduction.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from data.card import Card, Tag
from engine.game_state import GameState


def _spell(name):
    c = Card(name=name, mana_cost="{U}", cmc=1, type_line="Instant")
    c.tags = set()
    return c


def _game(card, instants_in_graveyard, **mana):
    with contextlib.redirect_stdout(io.StringIO()):
        gs = GameState([])
    gs.zones.hand = [card]
    gs.zones.graveyard = [_spell("Opt") for _ in range(instants_in_graveyard)]
    for color, n in mana.items():
        setattr(gs.mana_pool, color, n)
    return gs


def _hearth():
    c = Card(name="Hearth Elemental", mana_cost="{5}{R}", cmc=6, type_line="Creature - Elemental",
             power="4", toughness="5")
    c.tags = {Tag.CREATURE}
    return c


def _crab():
    c = Card(name="Eddymurk Crab", mana_cost="{5}{U}{U}", cmc=7, type_line="Creature - Elemental Crab",
             power="5", toughness="5")
    c.tags = {Tag.CREATURE}
    return c


def _cast(gs, card):
    with contextlib.redirect_stdout(io.StringIO()):
        return gs.cast_spell(card)


def test_full_price_with_an_empty_graveyard():
    card = _hearth()
    gs = _game(card, 0, R=1, U=4)
    assert not gs.can_cast(card) and not _cast(gs, card)
    gs = _game(card, 0, R=1, U=5)
    assert gs.can_cast(card) and _cast(gs, card) and gs.mana_pool.total() == 0


def test_each_instant_in_the_graveyard_takes_one_off():
    card = _hearth()
    gs = _game(card, 3, R=1, U=2)                 # {5}{R} less 3 = {2}{R}
    assert gs.can_cast(card) and _cast(gs, card) and gs.mana_pool.total() == 0
    gs = _game(_hearth(), 3, R=1, U=1)
    assert not gs.can_cast(gs.zones.hand[0])


def test_the_colored_part_is_never_discounted():
    card = _crab()
    gs = _game(card, 12, U=1, R=3)                # {U}{U} is still owed
    assert not gs.can_cast(card) and not _cast(gs, card)
    gs = _game(card, 12, U=2)
    assert gs.can_cast(card) and _cast(gs, card) and gs.mana_pool.total() == 0


def test_the_discount_does_not_stay_on_the_pool():
    card = _hearth()
    gs = _game(card, 5, R=1, U=3)
    assert _cast(gs, card)
    assert gs.mana_pool.cost_reduction == 0 and gs.mana_pool.total() == 3
    other = Card(name="Bear", mana_cost="{3}{U}", cmc=4, type_line="Creature - Bear",
                 power="2", toughness="2")
    other.tags = {Tag.CREATURE}
    gs.zones.hand = [other]
    assert not gs.can_cast(other)                 # three mana does not buy a four-drop


def test_an_apl_set_discount_is_not_added_twice():
    card = _hearth()
    gs = _game(card, 2, R=1, U=2)                 # needs {3}{R}; has three
    gs.mana_pool.cost_reduction = 2               # the APL set the same discount by hand
    assert not gs.can_cast(card)


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
    print("test_own_cost_reduction: OK")
