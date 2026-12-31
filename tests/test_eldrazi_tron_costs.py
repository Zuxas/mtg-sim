"""Eldrazi Tron pilot: costs and the legend rule.

1. A seven-drop costs seven mana. The cost used to come out of the Tron bonus mana only,
   so the lands' own mana was still there afterwards.
2. A second Ugin, Eye of the Storms is not cast while one is in play (legendary).

Run: python tests/test_eldrazi_tron_costs.py
"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from apl import eldrazi_tron_match as m             # noqa: E402
from data.deck import load_deck_from_file           # noqa: E402
from engine.game_state import GameState             # noqa: E402

DECK = "decks/eldrazi_tron_modern.txt"
TRON = ["Urza's Mine", "Urza's Power Plant", "Urza's Tower"]


def _game(hand, extra_board=()):
    with contextlib.redirect_stdout(io.StringIO()):
        main, _sb = load_deck_from_file(DECK)
    pool = list(main)

    def take(name):
        c = next(x for x in pool if x.name == name)
        pool.remove(c)
        return c

    me, opp = GameState(mainboard=[], on_play=True), GameState(mainboard=[], on_play=False)
    me.turn = 5
    me.land_played = True
    for n in TRON:                                   # Tron: seven mana from three lands
        land = take(n)
        land.tapped = False
        me.zones.battlefield.append(land)
    for n in extra_board:
        me.zones.battlefield.append(take(n))
    for n in hand:
        me.zones.hand.append(take(n))
    return me, opp


def test_seven_drop_costs_seven():
    me, opp = _game([m.DEVOURER])
    with contextlib.redirect_stdout(io.StringIO()):
        m.EldraziTronMatchAPL().main_phase_match(me, opp)
    assert any(c.name == m.DEVOURER for c in me.zones.battlefield)
    assert me.mana_pool.total() == 0, me.mana_pool.total()


def test_no_second_ugin():
    me, opp = _game([m.UGIN], extra_board=[m.UGIN])
    with contextlib.redirect_stdout(io.StringIO()):
        m.EldraziTronMatchAPL().main_phase_match(me, opp)
    assert sum(1 for c in me.zones.battlefield if c.name == m.UGIN) == 1
    assert any(c.name == m.UGIN for c in me.zones.hand)


if __name__ == "__main__":
    test_seven_drop_costs_seven()
    test_no_second_ugin()
    print("ok")
