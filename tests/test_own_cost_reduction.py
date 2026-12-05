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


def _flock():
    c = Card(name="Sunderflock", mana_cost="{7}{U}{U}", cmc=9, type_line="Creature - Elemental",
             power="5", toughness="5")
    c.tags = {Tag.CREATURE}
    return c


def test_a_separate_discount_stacks_with_the_cards_own():
    card = _hearth()
    gs = _game(card, 2, R=1, U=2)                 # {5}{R} less 2 = {3}{R}; three mana is one short
    assert not gs.can_cast(card)
    gs.mana_pool.cost_reduction = 1               # "spells you cast cost {1} less"
    assert gs.can_cast(card) and _cast(gs, card)
    assert gs.mana_pool.total() == 0 and gs.mana_pool.cost_reduction == 1


def test_sunderflock_discount_is_the_engines_alone():
    # Sunderflock costs {X} less, X = the greatest mana value among Elementals
    # you control. With a Hearth Elemental (6) out it costs {1}{U}{U}.
    flock = _flock()
    gs = _game(flock, 0, U=2)
    gs.zones.battlefield = [_hearth()]
    assert not gs.can_cast(flock)                 # two blue: the {1} is missing
    gs.mana_pool.R = 1
    assert gs.can_cast(flock) and _cast(gs, flock) and gs.mana_pool.total() == 0


def test_sunderflock_discount_stacks_with_a_blanket_reduction():
    flock = _flock()
    gs = _game(flock, 0, U=2)                     # {7}{U}{U} less 6 = {1}{U}{U}
    gs.zones.battlefield = [_hearth()]
    assert not gs.can_cast(flock)
    gs.mana_pool.cost_reduction = 1               # "spells you cast cost {1} less"
    assert gs.can_cast(flock) and _cast(gs, flock)
    assert gs.mana_pool.total() == 0 and gs.mana_pool.cost_reduction == 1


def test_no_pilot_writes_these_discounts_onto_the_pool():
    """Emry, Kappa Cannoneer and Sunderflock used to have their discount set
    on the pool by the pilot, so the engine needed an exception list to avoid
    counting it twice (#178). The pilots now ask gs.can_cast(card)."""
    import engine.game_state as g
    assert not hasattr(g.GameState, "_DISCOUNT_SET_BY_APL")
    for path in ("apl/affinity_match.py", "apl/izzet_spellementals_standard_match.py"):
        src = open(path, encoding="utf-8").read()
        assert "mana_pool.cost_reduction =" not in src, path


def test_the_pool_is_restored_when_paying_raises():
    card = _hearth()
    gs = _game(card, 3, R=1, U=2)
    gs.mana_pool.cost_reduction = 1

    def boom(mana_cost, cmc):
        raise RuntimeError("payment failed")

    try:
        gs._with_own_discount(card, boom)
    except RuntimeError:
        pass
    assert gs.mana_pool.cost_reduction == 1


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
    print("test_own_cost_reduction: OK")
